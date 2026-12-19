"""Who may open Piquet from another device: the key the host sets, each device's own sign-in, and the wait
after wrong keys. The machine running Piquet (the host) never needs the key.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import hashlib, hmac, json, os, re, secrets, socket, threading, time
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
from piquet.balance import *  # noqa: F401,F403
from piquet.signals import *  # noqa: F401,F403
from piquet.system import *  # noqa: F401,F403
from piquet.scheduler import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ access key and sign-ins

KEY_MIN = 4            # the shortest key the host may set
DEFAULT_KEY = "lahire"  # the key until the host sets its own: a machine with no screen can still be reached to set one
KEY_CHANGE = "change"  # signin_try's answer to the default key: set your own before going in
KEY_ROUNDS = 120_000   # PBKDF2 rounds: slow enough to make guessing a stolen hash costly, quick on a Pi
SIGNIN_DAYS = 365      # a device stays signed in this long, unless kicked or the key changes
FAIL_FREE = 5          # wrong keys an address may type before it has to wait
ACC_LOCK = threading.Lock()
SIGNINS = {}           # sha256 of a sign-in token: {"device", "made", "ip"}
FAILS = {}             # address: {"n": wrong keys since the last wait, "waits": waits so far, "until": time}


def local_cfg_set(**kv):
    """Write keys into config.local.json, the reader's own settings, and use them at once."""
    path = os.path.join(ROOT, "config.local.json")
    try:
        with open(path, encoding="utf-8") as f:
            local = json.load(f)
    except (OSError, ValueError):
        local = {}
    for k, v in kv.items():
        if v is None:
            local.pop(k, None)
            CFG.pop(k, None)
        else:
            local[k] = CFG[k] = v
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(local, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def key_hash(key, salt=None):
    """The key as kept: salted PBKDF2, so config.local.json never holds the key itself."""
    salt = salt or secrets.token_hex(16)
    return f"pbkdf2${salt}${hashlib.pbkdf2_hmac('sha256', key.encode('utf-8'), bytes.fromhex(salt), KEY_ROUNDS).hex()}"


def key_default():
    """True while no key has been set (nor sign-in turned off): other devices sign in with DEFAULT_KEY, and are
    asked to set their own the first time."""
    return not CFG.get("access_hash") and not CFG.get("access_key") and not CFG.get("access_off")


_DEFAULT_HASH = {}


def key_stored():
    """The kept hash, or the default key's while none is set. A key made before keys were hashed (access_key)
    becomes one the first time it is asked."""
    h = CFG.get("access_hash") or ""
    if not h and CFG.get("access_key"):
        h = key_hash(str(CFG["access_key"]))
        local_cfg_set(access_hash=h, access_key=None)
    if not h and key_default():
        h = _DEFAULT_HASH.get("h") or _DEFAULT_HASH.setdefault("h", key_hash(DEFAULT_KEY))
    return h


def key_is_set():
    return bool(key_stored())


def key_ok(key):
    h = key_stored()
    if not h or not key:
        return False
    try:
        _, salt, want = h.split("$")
        got = key_hash(str(key), salt).split("$")[2]
    except ValueError:
        return False
    return hmac.compare_digest(got, want)


def key_set(key):
    """Set the key to what the host typed, or none (None): every device signed in is signed out either way."""
    if key is not None:
        key = str(key)
        if len(key.strip()) < KEY_MIN:
            raise ValueError(f"The key needs at least {KEY_MIN} characters.")
        if len(key) > 200:
            raise ValueError("The key can be at most 200 characters.")
        if key == DEFAULT_KEY:
            raise ValueError("Pick a key of your own, not the default.")
    # Removing the key turns sign-in off: the default does not come back.
    local_cfg_set(access_hash=key_hash(key) if key else None, access_key=None, access_off=None if key else True)
    signins_end(None, "key changed" if key else "key removed")
    record("system", "access", "ok", "Access key changed: every other device signs in again" if key
           else "Access key removed: other devices are locked out until one is set")


def _tok(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def signins_load():
    if SIGNINS.get("_loaded"):
        return
    with ACC_LOCK:
        if SIGNINS.get("_loaded"):
            return
        cut = time.time() - SIGNIN_DAYS * 86400
        for k, v in (kv_get("signins", {}) or {}).items():
            if v.get("made", 0) > cut:
                SIGNINS[k] = v
        SIGNINS["_loaded"] = True


def _signins_save():
    kv_set("signins", {k: v for k, v in SIGNINS.items() if k != "_loaded"})


def signin_new(device, ip):
    """A new sign-in for one device: its token goes in the device's cookie, only its hash is kept here."""
    signins_load()
    token = secrets.token_urlsafe(32)
    with ACC_LOCK:
        SIGNINS[_tok(token)] = {"device": device, "made": time.time(), "ip": ip}
        _signins_save()
    return token


def signin_device(token):
    """The device a sign-in token belongs to, or None when it is not (or no longer) signed in."""
    if not token or not key_is_set():
        return None
    signins_load()
    s = SIGNINS.get(_tok(token))
    if not s or s.get("made", 0) < time.time() - SIGNIN_DAYS * 86400:
        return None
    return s.get("device") or "?"


def signins_end(device, why=""):
    """Sign out one device (every sign-in it has), or every device (None)."""
    signins_load()
    with ACC_LOCK:
        for k in [k for k, v in SIGNINS.items() if k != "_loaded" and (device is None or v.get("device") == device)]:
            SIGNINS.pop(k, None)
        _signins_save()


def signin_out(token):
    """The device signs itself out."""
    signins_load()
    with ACC_LOCK:
        if token and SIGNINS.pop(_tok(token), None):
            _signins_save()


def signin_wait(ip):
    """Seconds this address must still wait before trying a key again (0: it may try now)."""
    f = FAILS.get(ip)
    return max(0, int(f["until"] - time.time() + 0.999)) if f else 0


def signin_try(key, ip, device, new=None):
    """Check a typed key. Returns (token, None) when right, (None, why) when not. After FAIL_FREE wrong keys
    the address waits 1 minute, then 2, 4… (up to an hour), each wait after one more wrong key.
    The default key alone answers KEY_CHANGE: with `new`, the device's own key, it sets that key and the
    device goes in as Owner, since it is the one setting Piquet up."""
    if not key_is_set():
        return None, "No access key is set yet. On the computer running Piquet, open Devices, Access key and set one."
    if device_banned(device, ip):
        return None, "The host banned this device."
    if device_blocked(device, ip):
        return None, "The host blocked this device."
    wait = signin_wait(ip)
    if wait:
        return None, f"Too many wrong keys. Try again in {wait_txt(wait)}."
    if key_ok(key):
        FAILS.pop(ip, None)
        if key_default():
            if new is None:
                return None, KEY_CHANGE
            key_set(new)   # ValueError when the new key won't do
            access_upgrade()
            device_save(device, profile="owner")
            record("system", "access", "ok", f"Access key set from {ip}, which signed in with the default: it is Owner")
            return signin_new(device, ip), None
        device_new_profile(device)
        return signin_new(device, ip), None
    with ACC_LOCK:
        f = FAILS.setdefault(ip, {"n": 0, "waits": 0, "until": 0})
        f["n"] += 1
        if f["n"] >= FAIL_FREE:
            f["until"] = time.time() + min(3600, 60 * 2 ** f["waits"])
            f["waits"] += 1
            f["n"] = FAIL_FREE - 1   # after a wait, each wrong key brings the next, longer one
    record("system", "access", "warn", f"Wrong access key from {ip}")
    wait = signin_wait(ip)
    return None, f"That key is not right. Too many wrong keys: try again in {wait_txt(wait)}." if wait else "That key is not right."


def wait_txt(secs):
    return f"{secs} seconds" if secs < 60 else f"{(secs + 59) // 60} minute{'s' if secs > 60 else ''}"


def access_view(host=True):
    """Devices, Access key. Only the host (or an Owner) sees the link and code; the key itself is never shown, as it is not kept."""
    on = key_is_set()
    v = {"on": on, "default": key_default(), "host": host, "min": KEY_MIN, "local_only": CFG.get("host") in ("127.0.0.1", "localhost")}
    if host:
        link = lan_url()
        v.update(link=link, qr=qr_svg(link))
    return v


# ================================================================ device access: what each signed-in device may do

# Pages any profile may be given. The rest each go with an ability: Sources with "Edit sources", and so on.
# The Brief page is gone: its brief tools and BLUF are on the HUB (the Overview page), so a profile or a
# lock that named "brief" gets the HUB.
ACCESS_PAGES = {"overview": "HUB", "cip": "HUB dashboard", "war": "War Room", "commands": "Commands",
                "groups": "Groups", "handoffs": "Handoffs", "traces": "Traces and profiles", "mod": "Pages",
                "social": "Social", "shows": "Shows", "radio": "Radio", "wire": "The Wire", "library": "PROSE", "briefshow": "Display"}
ABILITIES = {"work": "Work on traces and profiles", "notes": "Notes, cork boards and reports", "pull": "Pull now (uses data)",
             "arrange": "Arrange pages", "dossiers": "Dossiers and sends", "editorial": "Editorial", "sources": "Edit sources",
             "settings": "Settings", "system": "System (update, restart, stop, purge)", "log": "Log", "maps": "Make maps",
             "prose_edit": "Edit PROSE issues and their findings", "prose_sign": "Sign off PROSE issues (signing editor)"}
ABILITY_PAGE = {"maps": ("maps", "graphics", "studio"), "sources": "sources", "dossiers": "dossiers", "editorial": ("pubs", "studio"), "prose_edit": "studio", "settings": "settings", "system": "system", "log": ("log", "tests")}
BUILTIN_PROFILES = {
    "owner": {"name": "Owner", "owner": True, "pages": list(ACCESS_PAGES), "abilities": list(ABILITIES),
              "about": "Everything, including the host-only controls"},
    # Full edits PROSE issues but does not sign them: sign-off is the Owner's, or a profile the Owner gives it to.
    "full": {"name": "Full", "pages": list(ACCESS_PAGES), "abilities": [a for a in ABILITIES if a != "prose_sign"],
             "about": "Everything except the host-only controls"},
    "work": {"name": "Read and work", "pages": list(ACCESS_PAGES), "abilities": ["work", "notes"],
             "about": "Every page that isn't host-only, plus traces, profiles, notes, cork boards and reports"},
    "read": {"name": "Read only", "pages": list(ACCESS_PAGES), "abilities": [],
             "about": "Every page that isn't host-only, changing nothing"},
}
DEFAULT_PROFILE = "work"
NO_ACCESS = "The host hasn't given this device access to that."
_ACC = {}


def access_upgrade():
    """Once, when device access arrives: every device that had signed in before keeps what it had (Full)."""
    if _ACC.get("ready"):
        return
    signins_load()
    with ACC_LOCK:
        if _ACC.get("ready"):
            return
        if not kv_get("access_ready"):
            had = {v.get("device") for k, v in SIGNINS.items() if k != "_loaded" and isinstance(v, dict)}
            d = dict(devices())
            for dev in set(d) | had:
                if dev and dev not in ("host", "?") and not (d.get(dev) or {}).get("profile"):
                    d[dev] = dict(d.get(dev) or {"first": time.time()}, profile="full")
            kv_set("devices", d)
            _DEV["d"] = d
            kv_set("access_ready", time.time())
        if not kv_get("tour_ready"):
            # The joined-device tour is for devices new since device access arrived: those signed in before it had the app already.
            ready_at, d = kv_get("access_ready") or time.time(), dict(devices())
            for dev, v in d.items():
                if dev != "host" and (v.get("first") or 0) <= ready_at and not v.get("toured"):
                    d[dev] = dict(v, toured=ready_at)
            kv_set("devices", d)
            _DEV["d"] = d
            kv_set("tour_ready", time.time())
        _ACC["ready"] = True


def custom_profiles():
    return kv_get("access_profiles", {}) or {}


def access_profiles():
    """Every profile: the built-ins first, then the host's own."""
    out = [dict(v, id=k, builtin=True, owner=bool(v.get("owner"))) for k, v in BUILTIN_PROFILES.items()]
    out += [dict(v, id=k, builtin=False, owner=False, about="") for k, v in sorted(custom_profiles().items(), key=lambda x: x[1]["name"].lower())]
    return out


def profile_of(pid):
    if pid in BUILTIN_PROFILES:
        return dict(BUILTIN_PROFILES[pid], id=pid)
    c = custom_profiles().get(pid)
    return dict(c, id=pid) if c else None


def default_profile():
    pid = kv_get("access_default") or DEFAULT_PROFILE
    return pid if pid != "owner" and profile_of(pid) else DEFAULT_PROFILE


def device_access(dev):
    """What a device may do: {"device", "profile", "name", "owner", "pages", "abilities"}. The host computer is
    always Owner; a device with no profile (or one whose profile was deleted) has the default."""
    if dev == "host":
        p = profile_of("owner")
    else:
        access_upgrade()
        p = profile_of((devices().get(dev) or {}).get("profile") or "") or profile_of(default_profile())
    ab = [a for a in ABILITIES if a in p["abilities"] and not (str(dev).startswith("agent-") and a in AGENT_NEVER_AB)]
    if str(dev).startswith("agent-"):
        p = dict(p, owner=False)
    had = set(p["pages"]) | ({"overview"} if "brief" in p["pages"] else set())
    pages = [k for k in ACCESS_PAGES if k in had] + [pg for a in ab if a in ABILITY_PAGE for pg in ((ABILITY_PAGE[a],) if isinstance(ABILITY_PAGE[a], str) else ABILITY_PAGE[a])]
    pages = list(dict.fromkeys(pages))
    out = {"device": dev, "profile": p["id"], "name": p["name"], "owner": bool(p.get("owner")), "host": dev == "host",
           "pages": pages, "abilities": ab, "toured": dev == "host" or bool((devices().get(dev) or {}).get("toured")), "lock": "",
           "start": (devices().get(dev) or {}).get("start") or "" if dev != "host" else "", "screen": screen_of(dev)}
    # Locked to one page (Devices): that page only, nothing else it may do, whatever its profile says.
    lock = (devices().get(dev) or {}).get("lock") or "" if dev != "host" else ""
    if lock and lock_page(lock):
        pg = [lock_page(lock)] + (view_pages(lock.split("=", 1)[1]) if lock.startswith("view=") else [])
        if lock == "briefshow":
            from piquet.displays import disp_pages
            pg += [x for x in disp_pages(dev) if x not in pg]
        out.update(owner=False, pages=pg, abilities=[], lock=lock, toured=True)
    return out


def lock_page(view):
    """The page a lock names ("war", "mod=traffic" for one of Your pages, "view=<id>" for a widget view), or ""."""
    k, _, rest = str(view or "").partition("=")
    k = "overview" if k == "brief" else k
    if k == "view":
        return "view" if any(x["id"] == rest for x in views_all()) else ""
    return k if k in ACCESS_PAGES else ""


def view_pages(vid):
    """The pages a widget view's widgets read from."""
    v = next((x for x in views_all() if x["id"] == vid), None)
    return sorted({VIEW_NEEDS[w["type"]] for w in (v or {}).get("widgets") or [] if w["type"] in VIEW_NEEDS})


def device_lock(dev, view, by):
    """The host or an Owner locks a device to one page, or ("" ) unlocks it."""
    if not by or not by.get("owner"):
        raise PermissionError(NO_ACCESS)
    if dev == "host":
        raise ValueError("The computer running Piquet is never locked.")
    if dev not in devices():
        raise LookupError("No such device")
    view = str(view or "")[:60]
    if view and not lock_page(view):
        raise ValueError("Pick one of Piquet's pages or widget views.")
    device_save(dev, lock=view)
    what = (f"the widget view {view_get(view[5:])['name']}" if view.startswith("view=") else ACCESS_PAGES[lock_page(view)] + (f" ({view.split('=', 1)[1]})" if "=" in view else "")) if view else ""
    record("system", "access", "ok", f"{device_label(dev)} " + (f"locked to {what}" if view else "unlocked"))
    return device_access(dev)


def device_toured(dev):
    """A joined device saw its tour: the host remembers, so it is shown once, wherever the device signs in from."""
    if dev and dev != "host" and dev in devices():
        device_save(dev, toured=time.time())


def device_new_profile(dev):
    """A device signing in for the first time starts on the default profile; one seen before keeps its own."""
    access_upgrade()
    if dev and dev != "host" and not (devices().get(dev) or {}).get("profile"):
        device_save(dev, profile=default_profile())
        guest_apply(dev)


# Guest access: what a device that has just been let in gets, set on Devices: its
# profile (the default profile), the page or widget view it starts on, and whether it is locked there. Only devices let
# in after it is set get it, unless "Apply to guests now" is pressed (devices on the guest profile, with no lock).
GUEST_DEFAULT = {"start": "", "lock": False}


def guest_cfg():
    g = {**GUEST_DEFAULT, **(kv_get("guest_access") or {})}
    if g["start"] and not lock_page(g["start"]):
        g.update(start="", lock=False)
    return dict(g, profile=default_profile())


def guest_save(b, confirm=False):
    """Save Guest access: {profile, start, lock}. A profile giving more than before needs confirm (NeedsConfirm)."""
    pid = str(b.get("profile") or default_profile())
    if pid != default_profile():
        default_set(pid, confirm)
    start = str(b.get("start") or "").strip()
    if start and not lock_page(start):
        raise ValueError("Pick a page or a widget view to start on.")
    lock = bool(b.get("lock")) and bool(start)
    kv_set("guest_access", {"start": start, "lock": lock})
    record("system", "access", "ok", f"Guest access: new devices start as {profile_of(default_profile())['name']}"
           + (f" on {start}" if start else "") + (", locked there" if lock else ""))
    return guest_cfg()


def guest_apply(dev):
    """Give a newly let-in device Guest access's start page (and lock)."""
    g = guest_cfg()
    if dev and dev != "host" and g["start"]:
        device_save(dev, start=g["start"], **({"lock": g["start"]} if g["lock"] else {}))


def guest_apply_now():
    """Apply Guest access to the devices on the guest profile that are not locked already. Returns how many."""
    g, n = guest_cfg(), 0
    for dev, v in list(devices().items()):
        if dev != "host" and (v.get("profile") or default_profile()) == g["profile"] and not v.get("lock") and not v.get("blocked"):
            guest_apply(dev)
            n += 1
    record("system", "access", "ok", f"Guest access applied to {n} device(s)")
    return n


class NeedsConfirm(ValueError):
    """A change that gives more access than before. The caller shows `delta` (what it adds) and sends it again with
    confirm, so no device gains pages or abilities from one stray pick."""
    def __init__(self, msg, delta):
        super().__init__(msg)
        self.delta = delta


def profile_delta(was, now):
    """What profile `now` gives that `was` does not, by name: {"owner", "pages", "abilities"}. `was` may be None
    (nothing), a profile id or a profile dict."""
    a = profile_of(was) if isinstance(was, str) else was
    b = profile_of(now) if isinstance(now, str) else now
    a, b = a or {"pages": [], "abilities": []}, b or {"pages": [], "abilities": []}
    if a.get("owner"):
        return {"owner": False, "pages": [], "abilities": []}
    if b.get("owner"):
        return {"owner": True, "pages": [], "abilities": [ABILITIES[k] for k in ABILITIES if k not in (a.get("abilities") or [])]}
    return {"owner": False, "pages": [ACCESS_PAGES[k] for k in ACCESS_PAGES if k in (b.get("pages") or []) and k not in (a.get("pages") or [])],
            "abilities": [ABILITIES[k] for k in ABILITIES if k in (b.get("abilities") or []) and k not in (a.get("abilities") or [])]}


def delta_gate(was, now, confirm, who):
    """Refuse (NeedsConfirm) a change that gives more access, unless the caller confirmed having seen what it adds."""
    d = profile_delta(was, now)
    if (d["owner"] or d["pages"] or d["abilities"]) and not confirm:
        raise NeedsConfirm(f"{who} would get more access. Confirm to go ahead.", d)
    return d


def device_set_profile(dev, pid, by, confirm=False):
    """The host or an Owner (`by`, their access) gives a device a profile. Only an Owner grants Owner or changes one.
    A profile that gives more than the device has needs `confirm` (NeedsConfirm says what it adds)."""
    if not by or not by.get("owner"):
        raise PermissionError(NO_ACCESS)
    if dev == "host":
        raise ValueError("The computer running Piquet is always the Owner.")
    if dev not in devices():
        raise LookupError("No such device")
    p = profile_of(pid)
    if not p:
        raise LookupError("No such profile")
    delta_gate(device_access(dev)["profile"], pid, confirm, device_label(dev))
    device_save(dev, profile=pid)
    record("system", "access", "ok", f"{device_label(dev)} now has {p['name']}")
    return device_access(dev)


def _profile_clean(b):
    name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()[:40]
    if not name:
        raise ValueError("Give the profile a name.")
    asked = set(b.get("pages") or []) | ({"overview"} if "brief" in (b.get("pages") or []) else set())
    return {"name": name, "pages": [k for k in ACCESS_PAGES if k in asked],
            "abilities": [a for a in ABILITIES if a in (b.get("abilities") or [])]}


def profile_save(b, confirm=False):
    """A new profile of the host's own, or a change to one. The built-ins stay as they are. A change that gives the
    devices already on it more needs `confirm`."""
    pid = str(b.get("id") or "")
    if pid in BUILTIN_PROFILES:
        raise ValueError("The built-in profiles can't be changed.")
    p = _profile_clean(b)
    allp = custom_profiles()
    if pid and pid not in allp:
        raise LookupError("No such profile")
    if any(x["name"].lower() == p["name"].lower() and x["id"] != pid for x in access_profiles()):
        raise ValueError("A profile has that name already.")
    if pid and any(v.get("profile") == pid for k, v in devices().items() if k != "host"):
        delta_gate(dict(allp[pid], id=pid), p, confirm, f"Every device on {allp[pid]['name']}")
    pid = pid or "p-" + secrets.token_hex(4)
    allp = dict(allp, **{pid: p})
    kv_set("access_profiles", allp)
    record("system", "access", "ok", f"Access profile saved: {p['name']}")
    return dict(p, id=pid)


def profile_delete(pid):
    """Delete one of the host's profiles. Its devices move to the default (and the default to Read and work)."""
    if pid in BUILTIN_PROFILES:
        raise ValueError("The built-in profiles can't be deleted.")
    allp = dict(custom_profiles())
    p = allp.pop(pid, None)
    if not p:
        raise LookupError("No such profile")
    kv_set("access_profiles", allp)
    if kv_get("access_default") == pid:
        kv_set("access_default", DEFAULT_PROFILE)
    to = default_profile()
    moved = [dev for dev, v in devices().items() if v.get("profile") == pid]
    for dev in moved:
        device_save(dev, profile=to)
    record("system", "access", "ok", f"Access profile deleted: {p['name']}" + (f"; {len(moved)} device(s) moved to {profile_of(to)['name']}" if moved else ""))
    return moved


def default_set(pid, confirm=False):
    if pid == "owner":
        raise ValueError("New devices can't start as Owner.")
    if not profile_of(pid):
        raise LookupError("No such profile")
    delta_gate(default_profile(), pid, confirm, "Every new device")
    kv_set("access_default", pid)
    return pid


def devices_access_view():
    """Devices, Access key: every device with its profile, the profiles, and what new devices start as."""
    access_upgrade()
    rows = [{"id": k, "name": device_label(k), "kind": v.get("kind") or "computer", "words": v.get("words", ""),
             "color": v.get("color"), "last": v.get("last"), "blocked": bool(v.get("blocked")),
             "profile": device_access(k)["profile"]} for k, v in devices().items() if k != "host"]
    rows.sort(key=lambda x: -(x["last"] or 0))
    return {"devices": rows, "profiles": access_profiles(), "default": default_profile(),
            "pages": ACCESS_PAGES, "abilities": ABILITIES, "guest": guest_cfg(), "views": [{"id": v["id"], "name": v.get("name") or v["id"]} for v in views_all()]}


# Every route Piquet answers, and what a device needs to use it. A route missing here is refused (a test reads
# every route in the code and fails when one is missing). Needs:
#   open       any signed-in device          owner       the host computer or an Owner device
#   read       a device with any page        page:<id>   that page        ab:<id>   that ability
# A tuple is any one of them.
_R = {
    "GET": {
        "open": ["/api/access/request", "/", "/index.html", "/api/status", "/api/jobs", "/api/flags", "/api/display", "/api/notes", "/api/changes", "/api/pic", "/api/codemap", "/api/access", "/api/me",
                 "/api/pages", "/api/profile", "/api/estimate"],
        "read": ["/api/browse", "/api/studio/start", "/api/symbols", "/api/icons/file", "/api/turnover", "/api/view", "/api/timezones", "/api/picture", "/api/event", "/api/hot", "/api/topics", "/api/geo", "/api/briefs", "/api/report",
                 "/api/report/file", "/api/report/options", "/api/spread/pics", "/api/spread/pic", "/api/spread/lib",
                 "/api/popout", "/api/pastscan", "/api/balance", "/api/balance/file", "/api/balance/scope", "/api/balance/log", "/api/costs", "/api/writer/held", "/api/writer/get", "/api/writer/source", "/api/writer/drafts", "/api/writer/search"],
        "page:overview": ["/api/brief", "/api/encbrief", "/api/brief.txt", "/api/brief.doc"],
        ("page:briefshow", "page:overview"): ["/api/briefshow", "/api/display/show", "/api/display/v", "/api/display/item"],
        "page:cip": ["/api/shift", "/api/cip", "/api/cipmap", "/api/track", "/api/maplayers", "/api/maplayers/data", "/api/worldmap"],
        "page:war": ["/api/gfxcycle", "/api/gfxcycle/svg", "/api/war", "/api/war/world", "/api/theater", "/api/theaters", "/api/theatermap", "/api/incbf", "/api/battlefrom", "/api/counts", "/api/counts/scope", "/api/counts/countries", "/api/specs", "/api/strikes"],
        ("page:war", "page:commands"): ["/api/deployments", "/api/deployments/sources", "/api/signals", "/api/ground", "/api/pla", "/api/encounters", "/api/encounters/area", "/api/outages", "/api/advisories", "/api/actors", "/api/displaced", "/api/official"],
        ("page:war", "page:commands", "page:groups"): ["/api/unsc"],
        # An edition's owner says which page it belongs to: the server checks it again (enc_owner_need).
        ("page:war", "page:commands", "page:groups", "page:traces"): ["/api/encyclopedia", "/api/encyclopedia/page", "/api/encyclopedia/pdf", "/api/encyclopedia/custom", "/api/encyclopedia/custom/page"],
        "page:library": ["/api/library", "/api/library/page", "/api/library/send", "/api/library/pdf", "/api/library/sources", "/api/library/issue", "/api/library/build",
                         "/api/prose/builds", "/api/prose/build", "/api/prose/editor", "/api/prose/findings", "/api/prose/page", "/api/prose/file",
                         "/api/prose/element", "/api/prose/pageview", "/api/prose/reassess", "/api/prose/live", "/api/prose/studio", "/api/encounters/prose"],
        ("page:war", "page:commands", "page:cip"): ["/api/maplive", "/api/tfr", "/api/aircraft", "/api/airtrack", "/api/sats"],
        ("page:war", "page:commands", "page:traces", "page:cip"): ["/api/mapcountry", "/api/mapregion", "/api/provinces", "/api/provinces/status"],
        "page:commands": ["/api/commands", "/api/command", "/api/commands/manage"],
        "page:groups": ["/api/groups", "/api/group"],
        "page:handoffs": ["/api/handoffs", "/api/handoff", "/api/screport"],
        "page:traces": ["/api/traces", "/api/trace", "/api/trace/doc", "/api/trace/marks", "/api/trace/redline", "/api/trace/pic",
                        "/api/trace/export", "/api/trace/test", "/api/trace/suggest", "/api/entity", "/api/entity/marks",
                        "/api/lookup", "/api/fingerprints", "/api/fingerprint", "/api/fingerprints/sources", "/api/notes",
                        "/api/board", "/api/board/svg", "/api/board/search"],
        "page:mod": ["/api/module", "/api/calendar", "/api/elections", "/api/stack", "/api/stack/group", "/api/stack/item", "/api/stack/widget"],
        ("ab:settings", "ab:work"): ["/api/stack/search", "/api/stack/versions"],
        "page:social": ["/api/social"],
        "page:shows": ["/api/shows"],
        "page:radio": ["/api/radio"],
        "page:wire": ["/api/wire", "/api/wire/updates"],
        "ab:work": ["/api/lookup/wikidata", "/api/stars"],
        "ab:notes": ["/api/board/gdelt", "/api/live/state", "/api/live/poll", "/api/live/log"],
        # Recently deleted and revisions answer only for the kinds this device may edit (checked in the handler).
        ("ab:notes", "ab:maps", "ab:dossiers", "ab:editorial"): ["/api/trash", "/api/revs", "/api/revs/get", "/api/revs/compare"],
        "ab:sources": ["/api/sources/kind", "/api/sources.txt", "/api/inventory", "/api/mysources", "/api/maplayers/s2", "/api/maplayers/resolve"],
        "ab:dossiers": ["/api/dossiers", "/api/gfxpush", "/api/dossiers/encpages", "/api/dossiers/encpages/pdf"],
        "ab:maps": ["/api/graphics", "/api/graphics/get", "/api/graphics/svg", "/api/graphics/figures", "/api/graphics/sources", "/api/maps", "/api/maps/get", "/api/places", "/api/maps/pic", "/api/maps/thumb", "/api/maps/book", "/api/tiles", "/api/offline"],
        ("ab:dossiers", "ab:editorial"): ["/api/maps/targets", "/api/graphics/targets"],
        ("ab:editorial", "ab:dossiers"): ["/api/layouts/state"],
        ("ab:editorial", "ab:dossiers", "ab:notes"): ["/api/studio", "/api/pubs/get"],
        "ab:settings": ["/api/lexicon", "/api/tune", "/api/crawling", "/api/timezone", "/api/securedns", "/api/iprguard", "/api/chrome", "/api/network", "/api/network.csv",
                        "/api/storage", "/api/usage", "/api/setup/check", "/api/reports", "/api/notify", "/api/plugins", "/api/geonames"],
        "ab:system": ["/api/system", "/api/baseplan", "/api/bandwidth", "/api/history", "/api/usage/where"],
        "ab:log": ["/api/log", "/api/timings", "/api/tests", "/api/test", "/api/checks", "/api/encyclopedia/preprint", "/api/handfiles", "/api/evidence", "/api/evidence/preview", "/api/evidence/cleanproof", "/api/forces", "/api/strikes/import", "/api/strikes/audit", "/api/acceptance", "/api/ipguard", "/api/ipreputation", "/api/quarantine", "/api/claims", "/api/claims/trace", "/api/log/summary", "/api/activity", "/api/activity/item", "/api/activity/raw"],
        "owner": ["/api/chatbots", "/api/llm", "/api/agents", "/api/advisor", "/api/connections", "/api/keys", "/api/keys/acled", "/api/keys/ready", "/api/devices", "/api/access/requests", "/api/views", "/api/kiosks", "/api/screens", "/api/stack/script", "/api/displays"],
    },
    "POST": {
        "read": ["/api/turnover/open", "/api/turnover/mark", "/api/turnover/done"],
        "open": ["/api/sleep", "/api/wake", "/api/notes/clear", "/api/notes/switch", "/api/access/request", "/api/here", "/api/here/bye", "/api/signin", "/api/signout", "/api/live/join", "/api/estimate", "/api/toured", "/api/stack/checkin"],
        "ab:arrange": ["/api/pages", "/api/pins"],
        ("ab:settings", "ab:work"): ["/api/stack/seen", "/api/stack/close", "/api/stack/check", "/api/stack/reopen"],
        ("ab:settings",): ["/api/stack/host/save", "/api/stack/host/delete", "/api/stack/item/save", "/api/stack/item/retire", "/api/stack/item/restore",
                        "/api/stack/import/preview", "/api/stack/import/save", "/api/stack/cfg"],
        "page:library": ["/api/library/send", "/api/library/pickfor", "/api/agents/propose"],
        ("ab:maps", "ab:editorial", "ab:prose_edit"): ["/api/icons/add", "/api/icons/delete"],
        "page:cip": ["/api/shift/mark", "/api/shift/looked", "/api/shift/handover"],
        "ab:maps": ["/api/encyclopedia/custom/make", "/api/encyclopedia/custom/drop", "/api/graphics/mapedit", "/api/graphics/save", "/api/graphics/pic", "/api/graphics/delete", "/api/graphics/deletemany", "/api/graphics/duplicate", "/api/graphics/draft", "/api/graphics/render", "/api/maps/save", "/api/maps/delete", "/api/maps/picup", "/api/maps/elev", "/api/maps/duplicate", "/api/maps/printup", "/api/maps/book/make", "/api/maps/book/drop", "/api/offline/start", "/api/offline/stop", "/api/offline/remove"],
        "ab:log": ["/api/timings/clear", "/api/test/start", "/api/test/client", "/api/test/end", "/api/test/delete", "/api/test/mark", "/api/acceptance/mark", "/api/acceptance/check"],
        "ab:pull": ["/api/evidence/cleanproof", "/api/evidence/build", "/api/evidence/rollback", "/api/evidence/retire", "/api/evidence/resolve", "/api/claims/trace", "/api/library/themes", "/api/encyclopedia/build", "/api/encyclopedia/portrait", "/api/encyclopedia/draw", "/api/encyclopedia/rebuild", "/api/encyclopedia/month", "/api/run", "/api/baseplan/start", "/api/baseplan/stop", "/api/topic", "/api/incbf/start", "/api/incbf/stop", "/api/pastscan/start", "/api/pastscan/stop", "/api/balance/start", "/api/balance/stop", "/api/pla/fill", "/api/pla/import", "/api/encounters/import", "/api/pla/stop", "/api/geonames/start", "/api/geonames/stop", "/api/aircraft/set", "/api/sats/set", "/api/balance/un", "/api/forces/fetch", "/api/forces/read", "/api/forces/confirm", "/api/forces/import", "/api/forces/import/confirm", "/api/strikes/import", "/api/strikes/import/confirm", "/api/strikes/tally/delete", "/api/specs", "/api/event/check", "/api/simplycyber",
                    "/api/handoff", "/api/brief", "/api/entity/refresh", "/api/entity/job", "/api/trace/run", "/api/trace/wayback",
                    "/api/radio/listen"],
        "ab:work": ["/api/star", "/api/trace/start", "/api/trace/fromurl", "/api/trace/rebase", "/api/trace/end", "/api/trace/resume",
                    "/api/trace/edit", "/api/trace/delete", "/api/entity/save", "/api/entity/account", "/api/entity/confirm",
                    "/api/entity/unlink", "/api/entity/recid", "/api/entity/record", "/api/entity/check", "/api/entity/conn",
                    "/api/entity/notthem", "/api/entity/delete"],
        "ab:notes": ["/api/notes/save", "/api/notes/delete", "/api/board/save", "/api/board/image", "/api/board/article",
                     "/api/report", "/api/report/make", "/api/report/delete", "/api/writer/crawl", "/api/writer/make", "/api/writer/save",
                     "/api/writer/source", "/api/writer/read", "/api/writer/cite", "/api/writer/pic", "/api/writer/lib", "/api/writer/send", "/api/live/ops", "/api/live/hi", "/api/live/leave",
                     "/api/live/ask", "/api/live/start", "/api/live/end", "/api/live/enter", "/api/live/answer", "/api/live/set"],
        "ab:dossiers": ["/api/encyclopedia/send", "/api/library/editions", "/api/gfxpush/make", "/api/gfxpush/send", "/api/graphics/send", "/api/graphics/sendmany", "/api/graphics/wormhole/start", "/api/graphics/wormhole/job", "/api/maps/send", "/api/maps/wormhole/start", "/api/maps/wormhole/job", "/api/dossiers/save", "/api/dossiers/discover", "/api/dossiers/preview", "/api/dossiers/encpages/add", "/api/dossiers/quick",
                        "/api/dossiers/attachment", "/api/dossiers/next", "/api/dossiers/attachsize", "/api/dossiers/controls",
                        "/api/dossiers/test", "/api/dossiers/sample", "/api/dossiers/reissue", "/api/dossiers/duplicate",
                        "/api/dossiers/active", "/api/dossiers/delete", "/api/push", "/api/report/send", "/api/report/special",
                        "/api/tear/preview"],
        "ab:editorial": ["/api/library/topub", "/api/encyclopedia/topub", "/api/graphics/topub", "/api/maps/topub", "/api/pubs/save", "/api/pubs/attach", "/api/pubs/delete", "/api/pubs/cache", "/api/pubs/refresh",
                         "/api/pubs/send", "/api/layouts/delete", "/api/layouts/get", "/api/layouts/back", "/api/themes/save",
                         "/api/themes/delete", "/api/magazine/make", "/api/magazine/options", "/api/magazine/wormhole/size",
                         "/api/magazine/wormhole/start", "/api/magazine/wormhole/job", "/api/magazine/estimate",
                         "/api/magazine/stories", "/api/magazine/remake", "/api/magazine/preset", "/api/people", "/api/accounts",
                         "/api/accounts/delete", "/api/seal", "/api/social/draft", "/api/social/post", "/api/profpart/freeze",
                         "/api/board/freeze"],
        ("ab:notes", "ab:maps", "ab:dossiers", "ab:editorial"): ["/api/trash/restore", "/api/revs/restore"],
        ("ab:editorial", "ab:dossiers"): ["/api/layouts/save", "/api/layouts/use"],
        ("ab:editorial", "ab:dossiers", "ab:notes"): ["/api/pubs/fordossier", "/api/pubs/file"],
        "ab:sources": ["/api/sources/off", "/api/sources/import", "/api/mysources", "/api/mysources/test", "/api/social/add",
                       "/api/social/remove", "/api/social/alert", "/api/shows/add", "/api/shows/channels", "/api/shows/times",
                       "/api/shows/remove", "/api/shows/retry", "/api/shows/paste", "/api/radio/find", "/api/radio/save",
                       "/api/radio/test", "/api/maplayers/add", "/api/maplayers/edit", "/api/maplayers/pull", "/api/maplayers/kml"],
        "ab:settings": ["/api/acceptance/family", "/api/display", "/api/plugins", "/api/provinces/get", "/api/profile", "/api/limits", "/api/usage", "/api/lexicon", "/api/tune", "/api/crawling", "/api/timezone", "/api/securedns", "/api/iprguard", "/api/chrome",
                        "/api/welcome", "/api/learnseen", "/api/politics", "/api/interest", "/api/notify", "/api/notify/test", "/api/groups/save",
                        "/api/groups/delete", "/api/theaters/save", "/api/theaters/retire", "/api/theaters/delete", "/api/balance/theaters",
                        "/api/theaters/baseline", "/api/commands/save", "/api/commands/reset"],
        ("ab:prose_edit", "ab:prose_sign"): ["/api/prose/editor"],
        "ab:prose_edit": ["/api/encounters/prose", "/api/prose/dispose", "/api/prose/edit", "/api/prose/undo", "/api/prose/revert", "/api/prose/reassess", "/api/prose/op", "/api/prose/piqb", "/api/prose/online"],
        "ab:prose_sign": ["/api/library/signoff", "/api/prose/candidate", "/api/prose/revoke"],
        "ab:system": ["/api/quarantine", "/api/claims", "/api/checks/start", "/api/checks/stop", "/api/checks/delete", "/api/checkupdate", "/api/selfupdate", "/api/updatecheck", "/api/purge", "/api/fingerprints/purge",
                      "/api/setup/install", "/api/setup/optout", "/api/sizelimit/run", "/api/system/restart", "/api/system/kill", "/api/system/service", "/api/system/app", "/api/system/stop", "/api/system/resume", "/api/setup/start",
                      "/api/system/stoppull", "/api/system/skiptopic", "/api/system/pause", "/api/system/pausepull",
                      "/api/system/sweep"],
        # Live acceptance checks send keyed sources their own test, as the Keys card's Test does: the owner's.
        "owner": ["/api/llm", "/api/llm/test", "/api/chatbots/add", "/api/chatbots/check", "/api/chatbots/relink", "/api/chatbots/remove", "/api/chatbots/find", "/api/chatbots/link",
                  "/api/chatbots/unlink", "/api/chatbots/hello", "/api/chatbots/commands",
                  "/api/agents/save", "/api/agents/revoke", "/api/agents/stop", "/api/agents/proposal", "/api/updatesource", "/api/guest/save", "/api/guest/apply", "/api/advisor/decide", "/api/acceptance/run", "/api/access", "/api/connections/kick", "/api/connections/unblock", "/api/connections/remove", "/api/connections/ban", "/api/connections/unban", "/api/connections/name", "/api/keys",
                  "/api/keys/test", "/api/keys/acled/import", "/api/keys/acled/pull", "/api/dossiers/cipher", "/api/dossiers/install", "/api/dossiers/message", "/api/devices/profile", "/api/profiles/save",
                  "/api/profiles/delete", "/api/profiles/default", "/api/access/decide", "/api/devices/welcome", "/api/devices/lock", "/api/views/save", "/api/views/delete", "/api/kiosks/save", "/api/kiosks/revoke", "/api/screens/save",
                  "/api/displays/save", "/api/displays/send", "/api/displays/clear", "/api/displays/add"],
    },
}
ROUTE_NEEDS = {(m, path): need for m, table in _R.items() for need, paths in table.items() for path in paths}


def route_need(method, path):
    """What a route needs, or None for one Piquet doesn't have (refused)."""
    return ROUTE_NEEDS.get(("POST" if method == "POST" else "GET", path))


def access_allows(acc, need):
    if need is None or not acc:
        return False
    if acc["owner"]:
        return True
    if isinstance(need, tuple):
        return any(access_allows(acc, n) for n in need)
    if need == "open":
        return True
    if need == "read":
        return bool(acc["pages"])
    kind, _, what = need.partition(":")
    return what in acc["pages"] if kind == "page" else what in acc["abilities"] if kind == "ab" else False


# Alert settings a device with Settings (not an Owner) may read and change, without these: where email and texts
# go, the mail login, and the old single ntfy topic.
NOTIFY_SECRETS = ("smtp_host", "smtp_port", "smtp_user", "smtp_pass", "from", "to", "sms_to", "ntfy_topic", "ntfy_token", "ntfy_req_topic")
DOSSIER_SECRETS = ("topic", "req_topic", "links", "qr_android", "qr_web", "requests", "request_url", "request_qr", "token")


def dossier_redact(v):
    """A dossier reply as a device other than an Owner gets it: no ntfy topics, links or codes to subscribe with."""
    if isinstance(v, list):
        return [dossier_redact(x) for x in v]
    if isinstance(v, dict):
        out = {k: dossier_redact(x) for k, x in v.items() if k not in DOSSIER_SECRETS}
        if "topic" in v:
            out["hidden"] = True
        return out
    return v


# ================================================================ widget views
# A widget view is a page the host lays out on Devices: a grid twelve columns wide of widgets, each its own size,
# each reading what Piquet holds and kept current: a clock, a theater's Last 24h, the War Room's Unusual list, a map,
# the newest Flash and Immediate events, Taiwan's PLA counts, military aircraft, internet outages, travel advisories,
# key actors, a note. A device can be locked to a view (Devices), as to a page, and then may read only what its
# widgets need. Presets are views to start from.
VIEW_TYPES = {"gfx": "Infographics", "clock": "Clock", "sig": "Last 24h", "unusual": "Unusual in the last 24h", "map": "Map", "events": "Flash and Immediate events",
              "pla": "PLA activity around Taiwan", "air": "Military aircraft", "ioda": "Internet outages", "adv": "U.S. travel advisories",
              "unsc": "UN Security Council", "hum": "Displacement and food crisis", "actors": "Key actors", "note": "Note", "stack": "Stack Watch"}
# The pages a widget reads from, for a device locked to a view.
VIEW_NEEDS = {"gfx": "war", "sig": "war", "unusual": "war", "map": "war", "pla": "war", "air": "war", "ioda": "war", "adv": "war", "unsc": "war", "hum": "war", "actors": "war", "events": "overview", "stack": "mod"}
VIEW_MAX, VIEW_WIDGETS = 40, 24
VIEW_PRESETS = [
    {"id": "stackboard", "name": "Stack Watch board", "widgets": [{"type": "stack", "w": 12, "h": 9, "opts": {"look": "board"}}]},
    {"id": "wall", "name": "Wall", "widgets": [
        {"type": "unusual", "w": 8, "h": 4}, {"type": "clock", "w": 4, "h": 2, "opts": {"tz": "UTC", "label": "UTC"}},
        {"type": "events", "w": 4, "h": 2}, {"type": "map", "w": 12, "h": 6, "opts": {"src": "w:russia-ukraine"}}]},
    {"id": "ops", "name": "Ops desk", "widgets": [
        {"type": "events", "w": 6, "h": 4}, {"type": "unusual", "w": 6, "h": 4}, {"type": "ioda", "w": 4, "h": 3, "opts": {"kind": "command", "key": "eucom"}},
        {"type": "air", "w": 4, "h": 3, "opts": {"kind": "command", "key": "centcom"}}, {"type": "note", "w": 4, "h": 3, "opts": {"text": ""}}]},
    {"id": "taiwan", "name": "Taiwan watch", "widgets": [
        {"type": "clock", "w": 3, "h": 2, "opts": {"tz": "Asia/Taipei", "label": "Taipei"}}, {"type": "clock", "w": 3, "h": 2, "opts": {"tz": "Asia/Tokyo", "label": "Tokyo"}},
        {"type": "sig", "w": 6, "h": 4, "opts": {"theater": "taiwan-scs"}}, {"type": "pla", "w": 6, "h": 5},
        {"type": "map", "w": 6, "h": 5, "opts": {"src": "w:taiwan-scs"}}, {"type": "actors", "w": 12, "h": 3, "opts": {"theater": "taiwan-scs"}}]},
    {"id": "ukraine", "name": "Ukraine watch", "widgets": [
        {"type": "clock", "w": 3, "h": 2, "opts": {"tz": "Europe/Kyiv", "label": "Kyiv"}}, {"type": "clock", "w": 3, "h": 2, "opts": {"tz": "Europe/Moscow", "label": "Moscow"}},
        {"type": "sig", "w": 6, "h": 4, "opts": {"theater": "russia-ukraine"}}, {"type": "map", "w": 8, "h": 6, "opts": {"src": "w:russia-ukraine"}},
        {"type": "ioda", "w": 4, "h": 6, "opts": {"kind": "theater", "key": "russia-ukraine"}}, {"type": "adv", "w": 6, "h": 3, "opts": {"kind": "theater", "key": "russia-ukraine"}},
        {"type": "actors", "w": 6, "h": 3, "opts": {"theater": "russia-ukraine"}}]},
]


def views_all():
    return kv_get("views") or []


def view_clean_widget(x):
    x = x if isinstance(x, dict) else {}
    t = x.get("type") if x.get("type") in VIEW_TYPES else "note"
    o = x.get("opts") if isinstance(x.get("opts"), dict) else {}
    opts = {k: str(v)[:2000 if k in ("text", "theaters", "ids", "kinds") else 80] for k, v in o.items() if k in ("tz", "label", "theater", "src", "kind", "key", "text", "theaters", "kinds", "ids", "every", "look")}
    return {"id": str(x.get("id") or "w" + secrets.token_hex(3))[:12], "type": t, "w": max(1, min(12, as_int(x.get("w"), 4))),
            "h": max(1, min(10, as_int(x.get("h"), 3))), "opts": opts}


def view_save(b):
    vs = views_all()
    vid = str(b.get("id") or "")
    name = clean(str(b.get("name") or ""))[:60]
    if not name:
        raise ValueError("Give the view a name.")
    v = {"id": vid if any(x["id"] == vid for x in vs) else "v" + secrets.token_hex(4), "name": name, "dark": bool(b.get("dark", True)),
         "widgets": [view_clean_widget(w) for w in (b.get("widgets") or [])[:VIEW_WIDGETS]], "updated": time.time()}
    vs = [v] + [x for x in vs if x["id"] != v["id"]]
    if len(vs) > VIEW_MAX:
        raise ValueError(f"Up to {VIEW_MAX} views. Delete one first.")
    kv_set("views", vs)
    record("system", "views", "info", f"Widget view saved: {name}")
    return v


def view_delete(vid):
    kv_set("views", [x for x in views_all() if x["id"] != vid])
    for dev, d in devices().items():
        if d.get("lock") == f"view={vid}":
            device_save(dev, lock="")
    return {"ok": True}


def view_get(vid):
    v = next((x for x in views_all() if x["id"] == vid), None)
    if not v:
        raise LookupError("No such view.")
    return v


def views_view():
    return {"views": views_all(), "presets": VIEW_PRESETS, "types": VIEW_TYPES,
            "theaters": [{"id": t["id"], "name": t["name"]} for t in load_theaters()],
            "commands": [{"id": c["id"], "name": c.get("short") or c["name"]} for c in commands_all() if c.get("kind") == "area"]}


# ================================================================ kiosk links
# A kiosk link opens one page or widget view on a screen that cannot type the key: a wall tablet, a browser left on,
# a Home Assistant Webpage card. Each is its own device, locked to what it shows, with its own token in the link; the
# page keeps the token and sends it with each request (an embedded page gets no cookies from another site), so it works
# inside Home Assistant's frame too. Revoke on Devices ends the link at once. Options: a slow pixel shift for screens
# left on, a theme, and whether it may be shown inside another site's page.
KIOSK_MAX = 30
KIOSK_THEMES = ("auto", "dark", "light")
KIOSK_BASES = ("plain", "street", "dark", "night", "topo", "sat")   # its maps' base (maps.js MZ_BASES, or the plain map)


def kiosks_all():
    return kv_get("kiosks") or []


def kiosk_url(k):
    return lan_url().rstrip("/") + "/kiosk/" + k["token"]


def kiosk_save(b, by):
    """Make a kiosk link (or change one): a name, what it shows, its options."""
    if not by or not by.get("owner"):
        raise PermissionError(NO_ACCESS)
    ks = kiosks_all()
    cur = next((x for x in ks if x["id"] == b.get("id")), None)
    name = clean(str(b.get("name") or (cur or {}).get("name") or ""))[:40]
    if not name:
        raise ValueError("Give the kiosk a name, such as Kitchen tablet.")
    show = str(b.get("show") or (cur or {}).get("show") or "")
    if not lock_page(show):
        raise ValueError("Pick the page or widget view it shows.")
    if not cur and len(ks) >= KIOSK_MAX:
        raise ValueError(f"Up to {KIOSK_MAX} kiosk links.")
    k = cur or {"id": "k" + secrets.token_hex(4), "device": "kiosk-" + secrets.token_hex(8), "token": secrets.token_urlsafe(24), "made": time.time(), "last": 0}
    k.update(name=name, show=show, shift=bool(b.get("shift", (cur or {}).get("shift", True))),
             theme=b.get("theme") if b.get("theme") in KIOSK_THEMES else (cur or {}).get("theme", "auto"),
             embed=bool(b.get("embed", (cur or {}).get("embed", True))),
             base=b.get("base") if b.get("base") in KIOSK_BASES else (cur or {}).get("base", "plain"),
             secs=max(5, min(300, as_int(b.get("secs"), (cur or {}).get("secs", 20)))))   # the Display's seconds a slide
    device_save(k["device"], name=name, kind="kiosk", words="Kiosk link", lock=show, profile="read", kiosk=k["id"])
    kv_set("kiosks", [k] + [x for x in ks if x["id"] != k["id"]])
    record("system", "access", "ok", f"Kiosk link {'changed' if cur else 'made'}: {name}")
    return kiosks_view()


def kiosk_revoke(kid, by):
    if not by or not by.get("owner"):
        raise PermissionError(NO_ACCESS)
    ks = kiosks_all()
    k = next((x for x in ks if x["id"] == kid), None)
    if not k:
        raise LookupError("No such kiosk link.")
    kv_set("kiosks", [x for x in ks if x["id"] != kid])
    device_save(k["device"], lock="", kicked=time.time(), kiosk="")
    signins_end(k["device"], "kiosk link revoked")
    record("system", "access", "ok", f"Kiosk link revoked: {k['name']}")
    return kiosks_view()


def kiosk_of(token):
    """The kiosk a token belongs to, or None (revoked or never made). Notes when it was last used."""
    if not token or len(token) < 20:
        return None
    for k in kiosks_all():
        if hmac.compare_digest(k["token"], token):
            if time.time() - (k.get("last") or 0) > 300:
                ks = kiosks_all()
                for x in ks:
                    if x["id"] == k["id"]:
                        x["last"] = time.time()
                kv_set("kiosks", ks)
            return k
    return None


def kiosk_for_device(dev):
    kid = (devices().get(dev) or {}).get("kiosk")
    return next((x for x in kiosks_all() if x["id"] == kid), None) if kid else None


# ================================================================ screen sizes
# Each device's screen, the size the Display lays its slides out to (then scaled to fit the real screen): a typical
# size for its kind, which the host can widen, narrow, heighten or shorten on Devices, Screens. A bigger size makes
# the type smaller on that screen, a smaller one bigger.
SCREEN_KINDS = {"phone": ("Phone", 390, 844), "tablet": ("Tablet", 1180, 820), "laptop": ("Laptop or desktop", 1440, 900), "tv": ("TV or monitor", 1920, 1080)}
SCREEN_OF_KIND = {"phone": "phone", "tablet": "tablet", "computer": "laptop", "host": "tv", "kiosk": "tv"}
SCREEN_MIN, SCREEN_MAX = 200, 7680


def screen_of(dev):
    """{kind, w, h, dw, dh} for a device: its kind's typical size unless the host set one; dw, dh the typical size."""
    d = devices().get(dev) or {}
    s = d.get("screen") or {}
    k = s.get("kind") if s.get("kind") in SCREEN_KINDS else SCREEN_OF_KIND.get("host" if dev == "host" else d.get("kind") or "computer", "laptop")
    _, w0, h0 = SCREEN_KINDS[k]
    clamp = lambda v, dflt: max(SCREEN_MIN, min(SCREEN_MAX, int(v))) if str(v or "").isdigit() else dflt
    same = s.get("kind") == k
    return {"kind": k, "w": clamp(s.get("w"), w0) if same else w0, "h": clamp(s.get("h"), h0) if same else h0, "dw": w0, "dh": h0}


def screens_view():
    """Devices, Screens: every device (this computer first) with its screen size, and the kinds with their typical sizes."""
    D = devices()
    rows = [{"id": "host", "name": "This computer", "words": "The computer running Piquet", "screen": screen_of("host")}] + [
        {"id": k, "name": device_label(k), "words": v.get("words", ""), "last": v.get("last"), "screen": screen_of(k)}
        for k, v in sorted(D.items(), key=lambda kv: -(kv[1].get("last") or 0)) if k != "host" and not v.get("blocked")]
    return {"devices": rows, "kinds": [{"id": k, "name": n, "w": w, "h": h} for k, (n, w, h) in SCREEN_KINDS.items()]}


def screen_save(b):
    """Set a device's screen: {device, kind, w, h}; reset: back to its kind's typical size."""
    dev = str(b.get("device") or "")
    if dev != "host" and dev not in devices():
        raise ValueError("No such device.")
    if b.get("reset"):
        device_save(dev, screen={})
        return screens_view()
    k = str(b.get("kind") or "")
    if k not in SCREEN_KINDS:
        raise ValueError("Pick phone, tablet, laptop or TV.")
    cur = screen_of(dev)
    _, w0, h0 = SCREEN_KINDS[k]
    num = lambda v, dflt: max(SCREEN_MIN, min(SCREEN_MAX, int(float(v)))) if isinstance(v, (int, float)) or str(v or "").replace(".", "", 1).isdigit() else dflt
    w, h = (num(b.get("w"), cur["w"]), num(b.get("h"), cur["h"])) if k == cur["kind"] else (w0, h0)
    device_save(dev, screen={"kind": k, "w": w, "h": h})
    return screens_view()


def kiosks_view():
    pages = connections_view(1)["pages"]
    names = {p["id"]: p["name"] for p in pages}
    return {"kiosks": [{**{k_: v for k_, v in k.items() if k_ != "token"}, "url": kiosk_url(k), "shows": names.get(k["show"], k["show"])} for k in kiosks_all()],
            "pages": pages, "themes": list(KIOSK_THEMES), "bases": list(KIOSK_BASES)}


# ================================================================ the welcome page and access requests
# What a device that is not signed in sees: the host's own title and message over the key field, and, when the host
# allows it, Request access: a name, a message and a profile from those the host offers. The host decides on the
# Devices page (approve with a profile, deny, or deny and block); an approved device signs itself in on its next look.
WELCOME_DEFAULT = {"title": "", "message": "", "requests": True, "offer": ["read", "work"], "key": True}
REQ_KEEP = 200
REQ_PER_IP_HOUR = 5
REQ_ISSUE_SECS = 600       # an approved device has this long to pick up its sign-in


def welcome_cfg():
    w = {**WELCOME_DEFAULT, **(kv_get("welcome_page") or {})}
    have = {p["id"] for p in access_profiles() if not p.get("owner")}
    w["offer"] = [p for p in w.get("offer") or [] if p in have]
    return w


def welcome_save(b):
    have = {p["id"] for p in access_profiles() if not p.get("owner")}
    w = {"title": clean(str(b.get("title") or ""))[:60], "message": str(b.get("message") or "").strip()[:1000],
         "requests": bool(b.get("requests", True)), "key": bool(b.get("key", True)),
         "offer": [p for p in dict.fromkeys(b.get("offer") or []) if p in have][:10]}
    if not w["key"] and not w["requests"]:
        raise ValueError("Keep the key field or Request access: a new device needs one way in.")
    kv_set("welcome_page", w)
    record("system", "welcome", "info", "Welcome page changed")
    return welcome_cfg()


def welcome_offer():
    w = welcome_cfg()
    return [{"id": p["id"], "name": p["name"]} for p in access_profiles() if p["id"] in w["offer"]]


def requests_all():
    return kv_get("access_requests") or []


def request_new(device, ip, ua, b):
    """A device asks for access. One waiting request a device; a few an address an hour."""
    w = welcome_cfg()
    if not w["requests"]:
        raise PermissionError("The host is not taking requests here.")
    if device_banned(device, ip):
        raise PermissionError("The host banned this device.")
    if device_blocked(device, ip):
        raise PermissionError("The host blocked this device.")
    name = clean(str(b.get("name") or ""))[:40]
    if not name:
        raise ValueError("Give your name, so the host knows who is asking.")
    prof = str(b.get("profile") or "")
    if prof and prof not in w["offer"]:
        raise ValueError("Pick one of the kinds of access offered.")
    rows = requests_all()
    now = time.time()
    if sum(1 for r in rows if r["ip"] == ip and now - r["at"] < 3600) >= REQ_PER_IP_HOUR:
        raise PermissionError("Too many requests from this address. Try again later.")
    rows = [r for r in rows if not (r["device"] == device and r["status"] == "pending")]
    words, kind = ua_info(ua)
    r = {"id": "rq" + secrets.token_hex(5), "device": device, "ip": ip, "mac": mac_of(ip) or "", "ua": ua[:300], "kind": kind,
         "words": words, "name": name, "message": str(b.get("message") or "").strip()[:500], "profile": prof, "at": now, "status": "pending"}
    kv_set("access_requests", ([r] + rows)[:REQ_KEEP])
    record("system", "access", "info", f"Access requested by {name} ({words or ip})", r["message"])
    return {"status": "pending", "id": r["id"]}


def request_status(device):
    """This device's newest request: pending, denied, or approved with whether a sign-in is due."""
    r = next((x for x in requests_all() if x["device"] == device), None)
    if not r:
        return {"status": ""}
    due = r["status"] == "approved" and time.time() - (r.get("decided") or 0) < REQ_ISSUE_SECS
    return {"status": r["status"], "due": due, "note": r.get("note", "")}


def request_decide(rid, approve, profile="", block=False, note="", by=None, confirm=False):
    """The host or an Owner (`by`, their access) decides a request: approved with a profile, or denied (and blocked).
    Approving with more than new devices start with needs `confirm`."""
    if not by or not by.get("owner"):
        raise PermissionError(NO_ACCESS)
    rows = requests_all()
    r = next((x for x in rows if x["id"] == rid), None)
    if not r:
        raise LookupError("No such request.")
    if r["status"] != "pending":
        raise ValueError("That request was already decided.")
    if approve:
        prof = profile or r.get("profile") or default_profile()
        if not profile_of(prof):
            raise ValueError("Pick a profile.")
        delta_gate(default_profile(), prof, confirm, r["name"] or "This device")
        device_save(r["device"], name=r["name"], kind=r["kind"], words=r["words"], blocked=False)
        device_set_profile(r["device"], prof, by, confirm=True)
        guest_apply(r["device"])
        r.update(status="approved", profile=prof)
    else:
        r["status"] = "denied"
        if block:
            device_save(r["device"], blocked=True, blocked_ip=r["ip"], name=r["name"], kind=r["kind"])
    r.update(decided=time.time(), note=str(note or "").strip()[:200])
    kv_set("access_requests", rows)
    record("system", "access", "info", f"Access request from {r['name']}: {r['status']}" + (" and blocked" if block else ""))
    return r


def requests_view():
    rows = requests_all()
    names = {p["id"]: p["name"] for p in access_profiles()}
    for r in rows:
        r["profile_name"] = names.get(r.get("profile") or "", "")
    return {"pending": [r for r in rows if r["status"] == "pending"], "decided": [r for r in rows if r["status"] != "pending"][:30],
            "welcome": welcome_cfg(), "profiles": [{"id": p["id"], "name": p["name"], "owner": bool(p.get("owner"))} for p in access_profiles()]}


# ================================================================ connections: who is on, from what, and kick

GONE_AFTER = 150      # seconds without a word from a device before it counts as gone (a hidden tab slows to a minute)
KEEP_DAYS = 30        # connections and what each did are kept this long
HOST_COLOR = "#E5484D"
COLORS = ["#3B82F6", "#22C55E", "#F59E0B", "#A855F7", "#06B6D4", "#EC4899", "#84CC16", "#F97316",
          "#14B8A6", "#6366F1", "#EAB308", "#8B5CF6"]
ONLINE = {}             # device id: its open connection {"id", "device", "host", "ip", "start", "last", "tabs": {page: time}, "view"}
ONLINE_LOCK = threading.Lock()
_SWEPT = {"at": 0, "pruned": 0, "boot": False, "began": time.time()}   # began: this run of Piquet


def ua_info(ua):
    """(what it is in words, kind) from a browser's user agent: "Chrome on Android", "phone"."""
    ua = ua or ""
    sysname = ("iPad" if "iPad" in ua else "iPhone" if "iPhone" in ua else "Android" if "Android" in ua
               else "ChromeOS" if "CrOS" in ua else "Windows" if "Windows" in ua
               else "macOS" if "Mac OS X" in ua or "Macintosh" in ua else "Linux" if "Linux" in ua else "")
    browser = ("Edge" if "Edg/" in ua else "Opera" if "OPR/" in ua else "Samsung Internet" if "SamsungBrowser" in ua
               else "Firefox" if "Firefox/" in ua or "FxiOS" in ua else "Chrome" if "Chrome/" in ua or "CriOS" in ua
               else "Safari" if "Safari/" in ua else "curl" if ua.startswith("curl/") else "")
    tablet = "iPad" in ua or "Tablet" in ua or ("Android" in ua and "Mobile" not in ua)
    phone = not tablet and ("Mobi" in ua or "iPhone" in ua or "Android" in ua)
    words = " on ".join(x for x in (browser, sysname) if x) or "Unknown browser"
    return words, "tablet" if tablet else "phone" if phone else "computer"


def mac_of(ip):
    """The device's hardware address from this machine's neighbour table (Linux, home network only)."""
    try:
        with open("/proc/net/arp", encoding="utf-8") as f:
            for line in f.read().splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 4 and parts[0] == ip and parts[3] != "00:00:00:00:00:00":
                    return parts[3].upper()
    except OSError:
        pass
    return ""


_DEV = {}   # the devices, kept in memory once read: every request asks whether its device is blocked


def devices():
    if "d" not in _DEV:
        _DEV["d"] = kv_get("devices", {}) or {}
    return _DEV["d"]


def device_save(dev, **kv):
    with ONLINE_LOCK:
        d = dict(devices())
        cur = dict(d.get(dev) or {"first": time.time()})
        if "color" not in cur:
            used = [x.get("color") for x in d.values()]
            cur["color"] = min(COLORS, key=lambda c: (used.count(c), COLORS.index(c)))
        cur.update({k: v for k, v in kv.items()})
        d[dev] = cur
        kv_set("devices", d)
        _DEV["d"] = d
    return cur


def device_blocked(dev, ip):
    d = devices()
    return bool((d.get(dev) or {}).get("blocked")) or any(v.get("blocked") and v.get("blocked_ip") == ip for v in d.values()) \
        or bool(device_banned(dev, ip))


def bans_all():
    return kv_get("device_bans") or []


def device_banned(dev, ip):
    """The ban that refuses this device, by its device id, its address or its hardware address, or None."""
    bans = bans_all()
    if not bans:
        return None
    mac = ""
    for b in bans:
        if b.get("device") == dev or (ip and b.get("ip") == ip):
            return b
        if b.get("mac"):
            mac = mac or (mac_of(ip) if ip else "")
            if mac and b["mac"] == mac:
                return b
    return None


def _rdns(cid, ip):
    """The network's name for the device, looked up apart so a slow answer holds nothing up."""
    try:
        name = socket.gethostbyaddr(ip)[0]
    except (OSError, UnicodeError):
        return
    with db() as c:
        c.execute("UPDATE conns SET rdns=? WHERE id=?", (name[:120], cid))


def conn_seen(dev, ip, ua, host=False, page="", start=False):
    """Every signed-in request lands here: it keeps the device's connection open, or opens one when the page
    says hello (heartbeat) or the device changes something (start). Returns the open connection, or None."""
    now = time.time()
    with ONLINE_LOCK:
        c = ONLINE.get(dev)
        if c and now - c["last"] > GONE_AFTER:
            c = None   # gone a while: the sweep ends it, and a new one opens
        if not c:
            if not (start or page):
                return None
            c = {"id": secrets.token_hex(8), "device": dev, "host": host, "ip": ip, "start": now, "last": now,
                 "tabs": {}, "view": "", "saved": now}
            old = ONLINE.get(dev)
            ONLINE[dev] = c
        else:
            old = None
        c["last"] = now
        if page:
            c["tabs"][page] = now
        new = c["start"] == now
    if old:
        conn_end(old, "timed out", old["last"])
    if new:
        mac = "" if host else mac_of(ip)
        with db() as k:
            k.execute("INSERT INTO conns(id, device, host, ip, mac, rdns, ua, start, last) VALUES(?,?,?,?,?,?,?,?,?)",
                      (c["id"], dev, int(host), ip, mac, "", (ua or "")[:400], now, now))
        words, kind = ua_info(ua)
        device_save(dev, last=now, ip=ip, ua=(ua or "")[:400], kind="host" if host else kind, words=words, mac=mac)
        if not host:
            record("system", "access", "info", f"Connected: {device_label(dev)} from {ip}")
            threading.Thread(target=_rdns, args=(c["id"], ip), daemon=True).start()
    elif now - c.get("saved", 0) > 30:
        c["saved"] = now
        with db() as k:
            k.execute("UPDATE conns SET last=? WHERE id=?", (now, c["id"]))
    return c


def conn_bye(dev, page):
    """A tab closed. The connection ends when its last tab has."""
    with ONLINE_LOCK:
        c = ONLINE.get(dev)
        if not c:
            return
        c["tabs"].pop(page, None)
        done = not c["tabs"]
        if done:
            ONLINE.pop(dev, None)
    if done:
        conn_end(c, "closed")


def conn_end(c, why, at=None):
    at = at or time.time()
    with db() as k:
        k.execute("UPDATE conns SET end=?, last=?, why=? WHERE id=? AND end IS NULL", (at, max(at, c.get("last", at)), why, c["id"]))
    if not c.get("host"):
        record("system", "access", "info", f"Disconnected ({why}): {device_label(c['device'])}")


def conn_sweep():
    """End connections gone quiet, those left open by a restart, and drop what is older than KEEP_DAYS."""
    now = time.time()
    if now - _SWEPT["at"] < 5:
        return
    _SWEPT["at"] = now
    if not _SWEPT["boot"]:
        _SWEPT["boot"] = True
        with db() as k:
            k.execute("UPDATE conns SET end=last, why='Piquet restarted' WHERE end IS NULL AND start < ?", (_SWEPT["began"],))
    with ONLINE_LOCK:
        for dev, c in list(ONLINE.items()):
            for page, t in list(c["tabs"].items()):
                if now - t > GONE_AFTER:
                    c["tabs"].pop(page, None)
            if now - c["last"] > GONE_AFTER:
                ONLINE.pop(dev, None)
                threading.Thread(target=conn_end, args=(c, "timed out", c["last"]), daemon=True).start()
    if now - _SWEPT["pruned"] > 3600:
        _SWEPT["pruned"] = now
        cut = now - KEEP_DAYS * 86400
        with db() as k:
            k.execute("DELETE FROM conn_events WHERE conn IN (SELECT id FROM conns WHERE start < ?)", (cut,))
            k.execute("DELETE FROM conns WHERE start < ?", (cut,))


def device_label(dev):
    if dev == "host":
        return "Host"
    d = devices().get(dev) or {}
    return d.get("name") or d.get("words") or "Unknown device"


def live_count():
    """Devices other than the host on now."""
    now = time.time()
    return sum(1 for c in list(ONLINE.values()) if not c["host"] and now - c["last"] <= GONE_AFTER)


def presence_view(me):
    """Where everyone is now, for every page to show: each open connection's page, colour and kind of device."""
    now, D, out = time.time(), devices(), []
    for dev, c in list(ONLINE.items()):
        if now - c["last"] > GONE_AFTER or not c.get("nav"):
            continue
        d = D.get(dev) or {}
        out.append({"id": c["id"], "name": device_label(dev), "host": bool(c["host"]), "me": dev == me, "nav": c["nav"],
                    "kind": "host" if c["host"] else d.get("kind") or "computer",
                    "color": HOST_COLOR if c["host"] else d.get("color") or COLORS[0]})
    out.sort(key=lambda x: (not x["host"], x["name"]))
    return out


def kick(dev, block=False):
    """Sign a device out now, and with block keep it (and its address) out until unblocked."""
    if dev == "host":
        raise ValueError("The host cannot be kicked.")
    signins_end(dev, "kicked")
    with ONLINE_LOCK:
        c = ONLINE.pop(dev, None)
    if c:
        conn_end(c, "kicked and blocked" if block else "kicked")
    d = devices().get(dev) or {}
    device_save(dev, kicked=time.time(), **({"blocked": True, "blocked_ip": d.get("ip", "")} if block else {}))
    record("system", "access", "ok", f"{'Kicked and blocked' if block else 'Kicked'}: {device_label(dev)}")


def unblock(dev):
    device_save(dev, blocked=False, blocked_ip="")
    record("system", "access", "ok", f"Unblocked: {device_label(dev)}")


def device_kiosk_check(dev):
    if dev == "host":
        raise ValueError("The computer running Piquet cannot be removed or banned.")
    if (devices().get(dev) or {}).get("kiosk"):
        raise ValueError("This is a kiosk link: revoke it under Kiosk links.")


def device_remove(dev):
    """Sign a device out and forget it: its name, profile, lock, requests and connections go. It can come back as a
    new device, with the key or a request, unless it is blocked or banned."""
    device_kiosk_check(dev)
    if dev not in devices():
        raise LookupError("No such device.")
    label = device_label(dev)
    signins_end(dev, "removed")
    with ONLINE_LOCK:
        ONLINE.pop(dev, None)
        d = dict(devices())
        d.pop(dev, None)
        kv_set("devices", d)
        _DEV["d"] = d
    kv_set("access_requests", [r for r in requests_all() if r["device"] != dev])
    with db() as c:
        c.execute("DELETE FROM conn_events WHERE conn IN (SELECT id FROM conns WHERE device=?)", (dev,))
        c.execute("DELETE FROM conns WHERE device=?", (dev,))
    record("system", "access", "ok", f"Removed: {label}")


def device_ban(dev):
    """Sign a device out and refuse it for good, by device, address and hardware address, until the ban is lifted;
    it cannot ask for access either."""
    device_kiosk_check(dev)
    d = devices().get(dev)
    if d is None:
        raise LookupError("No such device.")
    kick(dev)
    mac = d.get("mac") or (mac_of(d.get("ip", "")) if d.get("ip") else "")
    b = {"id": "ban" + secrets.token_hex(4), "device": dev, "name": device_label(dev), "words": d.get("words", ""),
         "ip": d.get("ip", ""), "mac": mac, "at": time.time()}
    kv_set("device_bans", [b] + [x for x in bans_all() if x["device"] != dev])
    kv_set("access_requests", [r for r in requests_all() if not (r["device"] == dev and r["status"] == "pending")])
    record("system", "access", "ok", f"Banned: {b['name']}" + (f" ({b['ip']}{', ' + mac if mac else ''})" if b["ip"] else ""))
    return b


def device_unban(bid):
    bans = bans_all()
    b = next((x for x in bans if x["id"] == bid or x["device"] == bid), None)
    if not b:
        raise LookupError("No such ban.")
    kv_set("device_bans", [x for x in bans if x is not b])
    record("system", "access", "ok", f"Ban lifted: {b['name']}")


def device_name(dev, name):
    device_save(dev, name=re.sub(r"\s+", " ", str(name or "")).strip()[:40])


def connections_view(hours=24, device=""):
    """Devices, Connections: who is on now and every connection in the window, newest first."""
    conn_sweep()
    cut = time.time() - max(1, min(24 * KEEP_DAYS, hours)) * 3600
    q, args = "SELECT id, device, host, ip, mac, rdns, ua, start, last, end, why, pages, actions, buttons FROM conns WHERE start >= ?", [cut]
    if device:
        q += " AND device = ?"
        args.append(device)
    rows = db().execute(q + " ORDER BY start DESC LIMIT 300", args).fetchall()
    keys = ["id", "device", "host", "ip", "mac", "rdns", "ua", "start", "last", "end", "why", "pages", "actions", "buttons"]
    D = devices()
    out = []
    for r in rows:
        x = dict(zip(keys, r))
        x["host"] = bool(x["host"])
        x["on"] = x["end"] is None and (ONLINE.get(x["device"]) or {}).get("id") == x["id"]
        x["words"], x["kind"] = ua_info(x["ua"])
        if x["host"]:
            x["kind"] = "host"
        x["name"] = device_label(x["device"])
        x["color"] = HOST_COLOR if x["host"] else (D.get(x["device"]) or {}).get("color", COLORS[0])
        x["blocked"] = bool((D.get(x["device"]) or {}).get("blocked"))
        out.append(x)
    devs = {k: {"name": device_label(k), "color": HOST_COLOR if k == "host" else v.get("color"), "kind": v.get("kind"),
                "words": v.get("words", ""), "blocked": bool(v.get("blocked")), "ip": v.get("ip", ""), "mac": v.get("mac", ""),
                "first": v.get("first"), "last": v.get("last"), "profile": device_access(k)["profile"], "lock": v.get("lock") or ""} for k, v in D.items()}
    banned = {b["device"] for b in bans_all()}
    for x in out:
        x["banned"] = x["device"] in banned
    for k, v in devs.items():
        v["banned"] = k in banned
    held = [{"device": k, "name": device_label(k), "words": v.get("words", ""), "ip": v.get("blocked_ip") or v.get("ip", ""),
             "mac": v.get("mac", "")} for k, v in D.items() if v.get("blocked") and k not in banned]
    return {"count": live_count(), "conns": out, "devices": devs, "keep_days": KEEP_DAYS, "blocked": held, "bans": bans_all(),
            "profiles": [{"id": p["id"], "name": p["name"]} for p in access_profiles()],
            "pages": [{"id": k, "name": v} for k, v in ACCESS_PAGES.items() if k != "mod"] + [{"id": f"mod={m}", "name": f"Your pages: {m}"} for m in enabled_modules(profile())]
            + [{"id": f"view={v['id']}", "name": f"Widget view: {v['name']}"} for v in views_all()]}


# ================================================================ what each device did

SECRET_FIELD = re.compile(r"key|pass|token|secret|smtp|cipher|phrase|value|auth|cookie", re.I)
QUIET_PATHS = ("/api/here", "/api/here/bye", "/api/signin", "/api/signout")


def redact(v, depth=0):
    """A request body as the log keeps it: secrets blanked, long text and lists cut short."""
    if depth > 3:
        return "…"
    if isinstance(v, dict):
        return {k: ("•••" if SECRET_FIELD.search(str(k)) and v[k] not in (None, "", False) else redact(x, depth + 1))
                for k, x in list(v.items())[:30]}
    if isinstance(v, list):
        return [redact(x, depth + 1) for x in v[:10]] + (["…"] if len(v) > 10 else [])
    if isinstance(v, str):
        return v if len(v) <= 160 else v[:160] + "…"
    return v


def action_words(path, body):
    """A change in words: the address's parts, and what it was done to when the request names it."""
    words = " ".join(x.replace("_", " ") for x in path.split("/")[2:] if x).strip() or path
    words = words[:1].upper() + words[1:]
    b = body if isinstance(body, dict) else {}
    for k in ("name", "title", "label", "view", "task", "what", "kind", "id", "owner", "device", "q", "topic"):
        v = b.get(k)
        if isinstance(v, (str, int)) and str(v).strip() and not SECRET_FIELD.search(k):
            return f"{words}: {str(v).strip()[:80]}"
    return words


def _events(c, rows, counter):
    if not c or not rows:
        return
    with db() as k:
        k.executemany("INSERT INTO conn_events(conn, ts, kind, what, detail) VALUES(?,?,?,?,?)",
                      [(c["id"], ts, kind, str(what)[:200], (detail or "")[:1500]) for ts, kind, what, detail in rows])
        k.execute(f"UPDATE conns SET {counter}={counter}+? WHERE id=?", (len(rows), c["id"]))


def conn_page(c, view, title=""):
    """The page a device is on, noted when it changes."""
    view = str(view or "")[:200]
    if not c or not view or c.get("view") == view:
        return
    c["view"], c["title"] = view, str(title or "")[:80]
    _events(c, [(time.time(), "page", c["title"] or view, view)], "pages")


def conn_buttons(c, clicks):
    """Buttons and links pressed, as the page saw them: their label, and the page they were on."""
    rows = []
    for x in (clicks if isinstance(clicks, list) else [])[:60]:
        if not isinstance(x, dict) or not str(x.get("label") or "").strip():
            continue
        ts = x.get("t") if isinstance(x.get("t"), (int, float)) and abs(x["t"] - time.time()) < 900 else time.time()
        rows.append((ts, "button", re.sub(r"\s+", " ", str(x["label"])).strip()[:120], str(x.get("view") or "")[:120]))
    _events(c, rows, "buttons")


def conn_action(c, path, body):
    """A change the device sent to Piquet."""
    if not c or path in QUIET_PATHS:
        return
    detail = json.dumps(redact(body), ensure_ascii=False, default=str) if body else ""
    _events(c, [(time.time(), "action", action_words(path, body), detail if detail not in ("{}", "[]") else "")], "actions")


def conn_events(cid):
    rows = db().execute("SELECT ts, kind, what, detail FROM conn_events WHERE conn=? ORDER BY ts, id LIMIT 3000", (cid,)).fetchall()
    return [{"ts": ts, "kind": k, "what": w, "detail": d} for ts, k, w, d in rows]


# ----- Agents: the owner's own AI tools (Claude Code, Codex, Hermes, OpenClaw ...) reaching Piquet with a key of their
# own. An agent is a device ("agent-<id>") with an access profile, an expiry and where it may reach from (this computer
# and the home network by default; remote only when ticked). Its key is shown once and kept only as a hash. Whatever
# its profile says, the Never list stays shut: owner routes, system, settings, pulls (bandwidth), PROSE sign-off,
# and anything that sends, posts or publishes. "Stop all agents" suspends every key at once.
AGENT_KINDS = ("Claude Code", "Codex", "Hermes", "Odysseus", "OpenClaw", "Other")
AGENT_DAYS = (0.34, 7, 30, 0)                 # 8 hours, 7 days, 30 days, until revoked
AGENT_REACH = ("local", "lan", "remote")
AGENT_NEVER_AB = {"system", "settings", "pull", "prose_sign", "arrange"}
AGENT_NEVER_RX = re.compile(r"/(?:send|sendmany|push|post|signoff|wormhole|topub|selfupdate|checkupdate|candidate|revoke)(?:/|$)")


def agents_all():
    return kv_get("agents", {}) or {}


def _agents_save(a):
    kv_set("agents", a)


def agent_save(b, by="host"):
    """Make an agent (its key returned once) or change one's name, profile, expiry or reach. ({agent, key})."""
    a = agents_all()
    aid = str(b.get("id") or "")
    if aid and aid not in a:
        raise LookupError("No such agent.")
    name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()[:60]
    if not name:
        raise ValueError("Give the agent a name.")
    kind = b.get("kind") if b.get("kind") in AGENT_KINDS else "Other"
    prof = profile_of(str(b.get("profile") or "read"))
    if not prof or prof.get("owner"):
        raise ValueError("An agent can't have an Owner profile.")
    reach = [r for r in AGENT_REACH if r in (b.get("reach") or ["local", "lan"])] or ["local"]
    days = float(b.get("days") if b.get("days") is not None else 7)
    if days not in AGENT_DAYS:
        raise ValueError("Pick 8 hours, 7 days, 30 days or until revoked.")
    key = ""
    rec = a.get(aid) or {"id": "a" + secrets.token_hex(4), "made": time.time(), "by": by}
    if not aid or b.get("rotate"):
        key = "pqa_" + secrets.token_urlsafe(32)
        rec["hash"] = _tok(key)
        rec["made"] = time.time()
    rec.update(name=name, kind=kind, profile=prof["id"], reach=reach, days=days,
               expires=0 if not days else rec["made"] + days * 86400, revoked=False)
    a[rec["id"]] = rec
    _agents_save(a)
    device_save("agent-" + rec["id"], name=f"{name} (agent)", profile=prof["id"], kind="agent")
    return {"agent": agent_public(rec), "key": key}


def agent_public(r):
    return {k: r.get(k) for k in ("id", "name", "kind", "profile", "reach", "days", "expires", "made", "revoked", "last", "calls")}


def agent_revoke(aid):
    a = agents_all()
    if aid not in a:
        raise LookupError("No such agent.")
    a[aid]["revoked"] = True
    _agents_save(a)
    return {"ok": True}


def agents_stop(on=True):
    """The kill switch: every agent's key stops (on) or works again (off)."""
    kv_set("agents_stopped", bool(on))
    return {"stopped": bool(on)}


def agent_reach_of(ip):
    if ip in ("127.0.0.1", "::1"):
        return "local"
    return "lan" if private_host(ip) else "remote"


def agent_device(token, ip):
    """The device id of a working agent key from this address, or None."""
    if not token or not token.startswith("pqa_") or kv_get("agents_stopped", False):
        return None
    a = agents_all()
    h = _tok(token)
    for r in a.values():
        if hmac.compare_digest(r.get("hash") or "", h):
            if r.get("revoked") or (r.get("expires") and time.time() > r["expires"]) or agent_reach_of(ip) not in (r.get("reach") or []):
                return None
            r["last"], r["calls"] = time.time(), int(r.get("calls") or 0) + 1
            if r["calls"] % 20 == 1:
                _agents_save(a)
            return "agent-" + r["id"]
    return None


def agent_route_ok(method, path, need):
    """Whether an agent may use a route at all: never the Never list, whatever its profile allows."""
    if AGENT_NEVER_RX.search(path):
        return False
    needs = need if isinstance(need, tuple) else (need,)
    return any(n not in ("owner",) and not (str(n).startswith("ab:") and n[3:] in AGENT_NEVER_AB) for n in needs)


def agents_view():
    return {"agents": sorted((agent_public(r) for r in agents_all().values()), key=lambda r: -(r.get("made") or 0)),
            "proposals": list(reversed(kv_get("agent_proposals", []) or []))[:200],
            "stopped": bool(kv_get("agents_stopped", False)), "kinds": AGENT_KINDS, "days": AGENT_DAYS, "reach": AGENT_REACH,
            "profiles": [{"id": p["id"], "name": p["name"]} for p in access_profiles() if not p.get("owner")]}



def agent_propose(dev, b):
    """A PROSE finding decision an agent proposes; the Owner signs it in Findings (or rejects it). Never a decision."""
    dec = str(b.get("decision") or "")
    if dec not in ("verified", "corrected", "removed"):
        raise ValueError("decision is verified, corrected or removed.")
    src = str(b.get("source") or "")[:500]
    if not src.startswith(("http://", "https://")):
        raise ValueError("Give the source link you read.")
    why = str(b.get("rationale") or "").strip()[:2000]
    if not why:
        raise ValueError("Give the rationale.")
    a = agents_all().get(str(dev).removeprefix("agent-")) or {}
    rec = {"id": "p" + secrets.token_hex(5), "at": time.time(), "agent": a.get("name") or str(dev), "kind": a.get("kind") or "",
           "build": str(b.get("build") or "")[:60], "fp": str(b.get("fp") or "")[:80], "decision": dec, "rationale": why, "source": src, "state": "waiting"}
    ps = (kv_get("agent_proposals", []) or [])[-499:] + [rec]
    kv_set("agent_proposals", ps)
    return {"proposal": rec["id"], "state": "waiting for the Owner"}


def agent_proposal_set(pid, state):
    if state not in ("done", "rejected", "waiting"):
        raise ValueError("state is done, rejected or waiting.")
    ps = kv_get("agent_proposals", []) or []
    for p in ps:
        if p["id"] == pid:
            p["state"], p["decided"] = state, time.time()
            kv_set("agent_proposals", ps)
            return {"ok": True}
    raise LookupError("No such proposal.")

__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']

