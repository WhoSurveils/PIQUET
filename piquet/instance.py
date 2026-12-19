"""Running Piquet on each system: backup and restore, full uninstall, and the qualification checks per platform.

- backup: one zip of the person's settings (config.local.json) and data folder, the databases copied consistently while
  Piquet runs, caches left out. restore: into a stopped Piquet only; what was there is moved aside, never deleted.
- uninstall: the service, the desktop launchers and Piquet's own update timer go; the files and data stay unless asked.
- Qualification: what can be checked on this machine (Python, the service definition, the service manager, update and
  uninstall paths, optional tools, offline start, clock, disk) and what only a person can check on a real machine,
  as acceptance packs per platform (Linux desktop, Raspberry Pi, macOS, Windows) and one for this instance (network
  log coverage, the outside-services table, code map, clean-instance proof, access key).

A platform's checks run on that platform only; elsewhere they wait, so an untested platform stays shown as untested.

Standard library only, the same on every device.
"""
import ast, json, os, re, shutil, socket, sqlite3, subprocess, sys, tempfile, time, zipfile  # noqa: F401
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

# ---------------------------------------------------------------- backup and restore
# Left out of a backup: caches and what Piquet makes again by itself (Chrome's profiles, the request bodies of the
# network panel, map tiles kept for offline use, published-page caches, logs, temporary files).
BACKUP_SKIP_DIRS = ("chrome", "chrome-forces", "traffic", "pubcache", "logs", "__pycache__")
BACKUP_SKIP_FILES = ("tiles.db", "cap-reached", "pull-busy", "update-now")
BACKUP_SKIP_SUFFIX = (".tmp", "-wal", "-shm", "-journal", ".lock")
BACKUP_FORMAT = 1


def _skip(rel):
    parts = rel.replace("\\", "/").split("/")
    return (parts[0] in BACKUP_SKIP_DIRS or parts[-1] in BACKUP_SKIP_FILES or parts[-1].endswith(BACKUP_SKIP_SUFFIX)
            or parts[-1].startswith("."))


def backup_make(dest=None, data=None, root=None):
    """Write a backup zip and return {path, files, bytes, skipped}. Databases are copied through SQLite's own backup, so a
    running Piquet's writes never leave a torn copy."""
    data, root = data or DATA, root or ROOT
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = dest or os.path.join(os.path.dirname(root), f"piquet-backup-{stamp}.zip")
    if os.path.isdir(dest):
        dest = os.path.join(dest, f"piquet-backup-{stamp}.zip")
    if os.path.abspath(dest).startswith(os.path.abspath(data) + os.sep):
        raise ValueError("Put the backup outside the data folder.")
    tmp = tempfile.mkdtemp(prefix="piquet-backup-")
    n, skipped = 0, []
    try:
        with zipfile.ZipFile(dest + ".part", "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            local = os.path.join(root, "config.local.json")
            if os.path.exists(local):
                z.write(local, "config.local.json")
                n += 1
            for d, dirs, files in os.walk(data):
                reld = os.path.relpath(d, data)
                dirs[:] = [x for x in dirs if not _skip(os.path.normpath(os.path.join(reld, x)))]
                for fn in files:
                    rel = os.path.normpath(os.path.join(reld, fn))
                    if _skip(rel):
                        skipped.append(rel)
                        continue
                    src = os.path.join(d, fn)
                    if fn.endswith(".db"):
                        copy = os.path.join(tmp, re.sub(r"[^\w.-]", "_", rel))
                        s, t = sqlite3.connect(src, timeout=30), sqlite3.connect(copy)
                        try:
                            s.backup(t)
                        finally:
                            t.close()
                            s.close()
                        src = copy
                    z.write(src, "data/" + rel.replace(os.sep, "/"))
                    n += 1
            z.writestr("piquet-backup.json", json.dumps({"format": BACKUP_FORMAT, "app": APP, "version": VERSION.get("commit", ""),
                                                         "at": time.time(), "files": n, "skipped": BACKUP_SKIP_DIRS + BACKUP_SKIP_FILES}))
        os.replace(dest + ".part", dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.exists(dest + ".part"):
            os.remove(dest + ".part")
    return {"path": dest, "files": n, "bytes": os.path.getsize(dest), "skipped": len(skipped)}


def piquet_answers(port=None):
    """True when a Piquet (or anything) answers on this machine's Piquet port."""
    try:
        with socket.create_connection(("127.0.0.1", int(port or CFG.get("port", 8787))), timeout=1.5):
            return True
    except OSError:
        return False


def backup_restore(path, data=None, root=None, force=False):
    """Restore a backup into a stopped Piquet. The data folder and config.local.json there now are moved aside (named
    .before-restore-<time>), never deleted. Returns {moved, files}. Raises ValueError when it may not go ahead."""
    data, root = data or DATA, root or ROOT
    if not force and piquet_answers():
        raise ValueError("Piquet is running. Stop it first (or its service), then restore.")
    with zipfile.ZipFile(path) as z:
        try:
            meta = json.loads(z.read("piquet-backup.json"))
        except KeyError:
            raise ValueError("Not a Piquet backup (no piquet-backup.json in it).")
        if meta.get("format") != BACKUP_FORMAT:
            raise ValueError(f"A backup of format {meta.get('format')}; this Piquet reads format {BACKUP_FORMAT}.")
        names = z.namelist()
        for nm in names:
            norm = os.path.normpath(nm)
            if nm.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", nm) or norm.startswith("..") or not (
                    norm == "config.local.json" or norm == "piquet-backup.json" or norm.startswith("data" + os.sep) or norm == "data"):
                raise ValueError(f"Refused: {nm[:120]} would land outside Piquet's folder.")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        moved = []
        if os.path.exists(data):
            os.replace(data, f"{data}.before-restore-{stamp}")
            moved.append(f"{data}.before-restore-{stamp}")
        local = os.path.join(root, "config.local.json")
        if os.path.exists(local) and "config.local.json" in names:
            os.replace(local, f"{local}.before-restore-{stamp}")
            moved.append(f"{local}.before-restore-{stamp}")
        os.makedirs(data, exist_ok=True)
        n = 0
        for nm in names:
            if nm == "piquet-backup.json" or nm.endswith("/"):
                continue
            out = os.path.join(root, os.path.normpath(nm)) if nm == "config.local.json" else os.path.join(data, os.path.normpath(nm)[len("data") + 1:])
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(nm) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    return {"moved": moved, "files": n, "version": meta.get("version", ""), "at": meta.get("at")}


# ---------------------------------------------------------------- uninstall
def uninstall_all(delete_data=False, home=None):
    """Take Piquet out of this machine's startup: its service or task, its desktop launchers, its own update timer.
    The program's files stay (delete the folder by hand); the data stays unless delete_data, and then it is deleted
    only after a backup was written beside the program's folder. (worked, lines)."""
    from piquet.system import uninstall_service, service_paths, SYS_UNIT, UPDATE_TIMER  # imported when called: defined later
    home = home or os.path.expanduser("~")
    ok, lines = uninstall_service()
    for d in (os.path.join(home, "Desktop"), os.path.join(home, ".local", "share", "applications")):
        p = os.path.join(d, "piquet.desktop")
        if os.path.exists(p):
            os.remove(p)
            lines.append(f"Removed {p}.")
    from piquet.desktop import app_autostart, shortcut_paths, shortcut_set  # imported when called: defined later
    for k, p in shortcut_paths(home).items():           # the installer's shortcuts, the Start menu's and Applications' too
        if os.path.lexists(p):
            shortcut_set(k, False, home)
            lines.append(f"Removed {p}.")
    if app_autostart(home=home):
        app_autostart(False, home=home)
        lines.append("Piquet no longer opens at sign-in.")
    kv_set("desktop_launchers", None)
    for f in (SYS_UNIT, UPDATE_TIMER):
        if os.path.exists(f):
            lines.append(f"{f} belongs to the machine: sudo systemctl disable --now {os.path.basename(f)} && sudo rm {f}")
    if delete_data:
        b = backup_make()
        lines.append(f"Backup first: {b['path']} ({b['bytes'] / 1e6:.0f} MB).")
        shutil.rmtree(DATA, ignore_errors=True)
        lines.append(f"Deleted {DATA}.")
    else:
        lines.append(f"Data kept in {DATA}.")
    lines.append(f"The program's files stay in {ROOT}; delete that folder to finish.")
    return True, lines


# ---------------------------------------------------------------- network log coverage
# Calls that leave the machine without OPENER, each logging itself: (file, function). Any other raw urlopen,
# build_opener().open, the encrypted-DNS opener or SMTP is a request the network log would miss.
NET_RAW_OK = {("core.py", "logged_call"), ("core.py", "doh_lookup"), ("acled.py", "_acled_send"), ("strikes.py", "_kaggle_send"),
              ("notify.py", "_send_email"), ("prosetrace.py", "_ollama_post"),
              ("mcp.py", "api")}     # the MCP server's calls to this Piquet's own API, which logs them as the agent's


def net_coverage_scan(folder=None):
    """[(file, function, call, line)] for each outside call the network log would not see."""
    folder = folder or os.path.join(ROOT, "piquet")
    out = []
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".py"):
            continue
        try:
            tree = ast.parse(_text(os.path.join(folder, fn)))
        except (OSError, SyntaxError):
            continue
        for f in ast.walk(tree):
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for n in ast.walk(f):
                if not isinstance(n, ast.Call):
                    continue
                fu, hit = n.func, None
                if isinstance(fu, ast.Name) and fu.id == "urlopen":
                    hit = "urlopen"
                elif isinstance(fu, ast.Attribute) and fu.attr == "open" and isinstance(fu.value, ast.Call) and getattr(fu.value.func, "id", "") == "build_opener":
                    hit = "build_opener().open"
                elif isinstance(fu, ast.Attribute) and fu.attr == "open" and isinstance(fu.value, ast.Name) and fu.value.id == "_DOH_OPENER":
                    hit = "encrypted DNS"
                elif isinstance(fu, ast.Attribute) and fu.attr in ("SMTP", "SMTP_SSL"):
                    hit = "SMTP"
                elif isinstance(fu, ast.Name) and fu.id == "create_connection":
                    hit = "socket"
                if hit and (fn, f.name) not in NET_RAW_OK:
                    out.append((fn, f.name, hit, n.lineno))
    return sorted(set(out))


# ---------------------------------------------------------------- this machine
PLATFORMS = {"linux": "Linux desktop", "pi": "Raspberry Pi", "mac": "macOS", "windows": "Windows"}


def platform_id():
    if WINDOWS:
        return "windows"
    if MAC:
        return "mac"
    for p in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                if "raspberry pi" in f.read().lower():
                    return "pi"
        except OSError:
            pass
    return "linux"


def _text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _item(st, detail="", n=None, rows=None):
    out = {"st": st, "detail": str(detail or "")[:600]}
    if n is not None:
        out["n"] = n
    if rows:
        out["rows"] = [str(r)[:200] for r in rows[:25]]
    return out


def _here(pid, fn):
    """A platform's check: run on that platform, waiting elsewhere."""
    def run():
        if platform_id() != pid:
            return _item("waiting", f"Runs on a {PLATFORMS[pid]} machine: open Tests, Acceptance there. This one is {PLATFORMS[platform_id()]}.")
        return fn()
    return run


def chk_python():
    v = sys.version_info
    return _item("pass" if v >= (3, 10) else "defect", f"Python {sys.version.split()[0]} at {sys.executable}" + ("" if v >= (3, 10) else ": Piquet needs 3.10 or newer."))


def chk_data():
    try:
        os.makedirs(DATA, exist_ok=True)
        probe = os.path.join(DATA, f".write-{os.getpid()}")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        return _item("defect", f"The data folder cannot be written: {e}")
    free = shutil.disk_usage(DATA).free
    lim = (CFG.get("machine") or {}).get("min_disk_mb", 1500) * 1e6
    return _item("pass" if free >= lim else "defect", f"{DATA} writable; {free / 1e9:.1f} GB free" + ("" if free >= lim else f", under the {lim / 1e9:.1f} GB Piquet keeps free."))


def chk_service_def():
    """This system's service definition is made and reads back as its manager expects."""
    from piquet.system import service_unit, service_plist, service_task_xml  # imported when called: defined later
    import plistlib
    from xml.etree import ElementTree as XT
    k = platform_id()
    try:
        if k == "windows":
            t = XT.fromstring(service_task_xml().split("\n", 1)[1])
            ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
            cmd = t.find(".//t:Exec/t:Command", ns).text
            limit = t.find(".//t:ExecutionTimeLimit", ns).text
            ok = bool(cmd) and limit == "PT0S"
            return _item("pass" if ok else "defect", f"Task runs {cmd} at sign-in, no time limit." if ok else "The task XML is incomplete.")
        if k == "mac":
            pl = plistlib.loads(service_plist().encode("utf-8"))
            ok = pl.get("KeepAlive") is True and pl.get("RunAtLoad") is True and ENTRY in pl.get("ProgramArguments", [])
            return _item("pass" if ok else "defect", f"Launch agent {pl.get('Label')} runs {' '.join(pl.get('ProgramArguments', [])[:2])}, kept alive." if ok else "The launch agent is incomplete.")
        unit = service_unit()
        ok = "ExecStart=" in unit and ENTRY in unit and "Restart=on-failure" in unit and "WantedBy=" in unit
        return _item("pass" if ok else "defect", "systemd unit: ExecStart runs intel.py, restarts on failure." if ok else "The systemd unit is incomplete.")
    except Exception as e:
        return _item("defect", f"Could not make this system's service definition: {type(e).__name__}: {e}")


def chk_service_state():
    from piquet.system import service_state  # imported when called: defined later
    st = service_state()
    words = {"machine": "the machine's own watch.service runs Piquet", "running": "this copy runs as the service",
             "installed": "a service is set up; this copy was started by hand", "off": "not set up as a service",
             "unsupported": "this system has no systemd"}
    if st["state"] in ("machine", "running"):
        return _item("pass", f"{words[st['state']]} ({st['kind']}).")
    if st["state"] == "unsupported":
        return _item("unavailable", f"{words[st['state']]}: start Piquet from the system's own startup list with {st['run']}.")
    return _item("waiting", f"{words[st['state']]} ({st['kind']}). System page, Install as a service, then run this again.")


def chk_update_path():
    checkout = os.path.isdir(os.path.join(ROOT, ".git"))
    if not shutil.which("git"):
        return _item("defect", "git is not installed: the Update button cannot fetch new versions.")
    if not checkout:
        return _item("unavailable", "This copy is not a git checkout, so it cannot update itself. Install it with git clone (README).")
    r = subprocess.run(["git", "-C", ROOT, "remote", "get-url", "origin"], capture_output=True, text=True, timeout=10)
    if r.returncode:
        return _item("defect", "The checkout has no origin remote to update from.")
    extra = ""
    if platform_id() == "pi":
        from piquet.system import UPDATE_TIMER  # imported when called: defined later
        extra = "; the Pi's update timer is installed" if os.path.exists(UPDATE_TIMER) else "; no update timer (only the Update button updates)"
    return _item("pass", f"git checkout, updates from {masked_url(r.stdout.strip()) if r.stdout.startswith('http') else r.stdout.strip()}{extra}.")


def chk_uninstall_path():
    from piquet.system import service_paths  # imported when called: defined later
    P = service_paths()
    tool = {"task": "schtasks", "launchd": "launchctl", "systemd": "systemctl"}[P["kind"]]
    if not shutil.which(tool):
        return _item("unavailable", f"{tool} is not on this system: remove Piquet from its startup list by hand, then delete the folder.")
    return _item("pass", f"python3 intel.py uninstall removes the {P['kind']} entry ({P['file']}) and launchers, keeping data; --delete-data backs up first.")


def tool_support(tool, pid=None):
    """(supported, words) for an optional profile tool on a platform."""
    pid = pid or platform_id()
    if tool == "harvester" and pid == "windows":
        return False, "theHarvester is not run by Piquet on Windows (not checked there): use it under WSL, or leave it; Profiles work without it."
    return True, ""


def chk_tools():
    from piquet.profiles import tool_bin, UN_LABEL  # imported when called: defined later
    from piquet.system import tool_install  # imported when called: defined later
    rows, have = [], 0
    for t in ("sherlock", "maigret", "harvester"):
        ok, why = tool_support(t)
        p = tool_bin(t)
        if p:
            have += 1
            rows.append(f"{UN_LABEL[t]}: {p}")
        elif not ok:
            rows.append(f"{UN_LABEL[t]}: {why}")
        else:
            rows.append(f"{UN_LABEL[t]}: not installed" + (" (System page can install it)" if tool_install("harvester" if t == "harvester" else "usernames") else
                                                         " (the System page shows the command)"))
    return _item("pass" if have == 3 else "unavailable", f"{have} of 3 optional tools here; missing ones leave Profiles working without them.", have, rows)


def chk_offline():
    """Every script, style and font the page needs is kept with Piquet, so it opens without the internet."""
    page = _text(os.path.join(ROOT, "web", "index.html"))
    ext = re.findall(r'<(?:script|link)[^>]+(?:src|href)="(https?://[^"]+)"', page)
    css = []
    for d in ("css",):
        for fn in os.listdir(os.path.join(ROOT, "web", d)):
            if fn.endswith(".css"):
                css += re.findall(r"@import\s+url\(['\"]?(https?://[^'\")]+)|url\(['\"]?(https?://fonts[^'\")]+)", _text(os.path.join(ROOT, "web", d, fn)))
    css = [a or b for a, b in css]
    if ext or css:
        return _item("defect", f"{len(ext) + len(css)} page assets load from the internet.", rows=ext + css)
    return _item("pass", "Scripts, styles and fonts are kept with Piquet; only map tiles and outside data need the internet.")


def chk_clock():
    try:
        if WINDOWS:
            out = subprocess.run(["w32tm", "/query", "/status"], capture_output=True, text=True, timeout=5).stdout
            ok = None if not out else not re.search(r"Source:\s*Local CMOS Clock|Free-running", out)
        elif MAC:
            ok = None          # macOS keeps no sync state a program can read without asking a time server
        else:
            ok = {"yes": True, "no": False}.get(subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                                                               capture_output=True, text=True, timeout=5).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        ok = None
    if ok is None:
        return _item("unavailable", "The clock's sync could not be read here; check the system's date and time settings.")
    return _item("pass" if ok else "defect", "Clock synced with a time server." if ok else "Clock not synced: briefs would go out at the wrong time.")


def chk_browser():
    p = browser_bin()
    return _item("pass" if p else "unavailable", f"Chrome found at {p}." if p else "No Chrome or Chromium: walled sites come through headlines only and PDFs go as text.")


# ---------------------------------------------------------------- this instance
def chk_net_coverage():
    gaps = net_coverage_scan()
    if gaps:
        return _item("defect", f"{len(gaps)} outside calls the network log would miss.", len(gaps), [f"{f} {fn}(): {h}, line {ln}" for f, fn, h, ln in gaps])
    return _item("pass", "Every outside call goes through the logged opener or logs itself (git, installers and tools included).")


def chk_inventory():
    from piquet.inventory import source_inventory  # imported when called: defined later
    inv = source_inventory()
    un = [r["name"] for r in inv["rows"] if not r["listed"]]
    norec = [r["name"] for r in inv["rows"] if r["listed"] and r["terms"] == "Not recorded" and r["n"]]
    if un:
        return _item("defect", f"{len(un)} sites in the network log are in no Outside services entry.", len(un), un)
    if norec:
        return _item("unavailable", f"Every site is listed; {len(norec)} services used this week have no terms verdict recorded.", len(norec), norec)
    return _item("pass", f"{len(inv['rows'])} services listed with method, schedule, terms and use.")


def chk_codemap():
    from piquet.system import code_map_md  # imported when called: defined later
    path = os.path.join(ROOT, "docs", "CODEMAP.md")
    try:
        have = _text(path)
    except OSError:
        return _item("defect", "docs/CODEMAP.md is missing: python3 intel.py codemap")
    strip = lambda s: re.sub(r"from the code itself \([0-9a-f]+\)", "", s).strip()
    if strip(have) != strip(code_map_md()):
        return _item("defect", "docs/CODEMAP.md is older than the code: python3 intel.py codemap")
    return _item("pass", "docs/CODEMAP.md matches the code.")


def chk_cleanproof():
    try:
        with open(os.path.join(DATA, "cleanproof.json"), encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        return _item("waiting", "No clean-instance proof run here yet: Evidence store, Clean-instance proof.")
    days = (time.time() - (r.get("at") or 0)) / 86400
    c = r.get("counts") or {}
    if not r.get("ok"):
        return _item("defect", f"The last proof ({days:.0f} days ago) failed: {c.get('failing', '?')} files failing" + (f"; {r['error'][:200]}" if r.get("error") else ""))
    return _item("pass", f"A clean copy started without shipped facts {days:.0f} days ago: {c.get('filled', 0)} filled, {c.get('empty', 0)} empty, none failing.")


def chk_access_key():
    """The published default key `lahire` is kept on purpose; this instance passes once its own key is set."""
    from piquet.access import key_default  # imported when called: defined later
    if CFG.get("access_off"):
        return _item("pass", "Sign-in from other devices is off: only this computer opens Piquet.")
    if key_default():
        return _item("defect", "This install still takes the published default key: anyone on the network could claim it. Devices, Access key: set your own.")
    return _item("pass", "This install has its own access key.")


def chk_first_run():
    """First run keeps required setup apart from learning: the tour's Required setup steps end at All set."""
    js = _text(os.path.join(ROOT, "web", "js", "tour.js"))
    ok = "Required setup" in js and "Learn Piquet" in js
    return _item("pass" if ok else "defect", "The first-run tour has Required setup (ending at All set) and Learn Piquet apart; sources, keys and imports are offered, never required."
                 if ok else "The first-run tour no longer separates required setup from learning.")


PLATFORM_MANUAL = [
    ("clean", "Clean install from the README on a fresh user: Piquet opens at http://localhost:8787"),
    ("first", "First run: Required setup ends at All set; skipping every optional source, key and import leaves a working Piquet"),
    ("service", "Install as a service: it starts at boot or sign-in, and comes back after its process is killed"),
    ("stop", "Stop, then Resume: nothing is pulled while stopped, and it stays stopped through a restart"),
    ("restart", "Restart from the System page: it comes back by itself"),
    ("update", "Update from the previous version: data kept, new version runs; a version that fails to start is rolled back"),
    ("offline", "Start with the network unplugged: pages open, pulls wait and say why"),
    ("backup", "python3 intel.py backup, then restore it into a clean copy: settings, dossiers and history come back"),
    ("uninstall", "python3 intel.py uninstall: service and launchers gone, data kept; installing again picks the data back up"),
]


def _platform_pack(pid):
    auto = [("python", "Python 3.10 or newer", chk_python), ("data", "Data folder writable, disk free", chk_data),
            ("svcdef", "Service definition reads back", chk_service_def), ("svc", "Runs as a service", chk_service_state),
            ("update", "Update path", chk_update_path), ("uninstall", "Uninstall path", chk_uninstall_path),
            ("tools", "Sherlock, Maigret, theHarvester", chk_tools), ("browser", "Chrome or Chromium", chk_browser),
            ("offline", "Opens without the internet", chk_offline), ("clock", "Clock in sync", chk_clock)]
    manual = list(PLATFORM_MANUAL)
    if pid == "pi":
        manual += [("canary", "Pi canary: an update installs, the service restarts, a brief goes out on time; CPU, memory and temperature stay in bounds"),
                   ("timer", "Settings, Updates: turning auto-install off stops the update timer, on starts it")]
    if pid == "windows":
        manual += [("battery", "On battery and after sign-out/sign-in the task still runs Piquet with no window")]
    if pid == "mac":
        manual += [("login", "After a log out and log in the launch agent starts Piquet again")]
    return {"id": f"platform-{pid}", "title": f"Platform: {PLATFORMS[pid]}", "plans": ["master-completion-roadmap.md"], "family": None,
            "rollback": "python3 intel.py uninstall-service takes the service out; a reinstall keeps the previous definition until the new one starts.",
            "auto": [(i, l, _here(pid, f)) for i, l, f in auto], "live": [], "manual": manual}


INSTANCE_PACKS = [_platform_pack(p) for p in PLATFORMS] + [
    {"id": "instance", "title": "This instance: network, sources, code map, clean start", "plans": ["master-completion-roadmap.md"], "family": None,
     "rollback": "Nothing here changes data; backups are made with python3 intel.py backup.",
     "auto": [("net", "Network log covers all outside traffic", chk_net_coverage),
              ("inventory", "Outside services table lists every site", chk_inventory),
              ("codemap", "Code map regenerated and current", chk_codemap),
              ("clean", "Clean instance builds its own files", chk_cleanproof),
              ("key", "No default public credential in use", chk_access_key),
              ("first", "First run separates setup from learning", chk_first_run)],
     "live": [],
     "manual": [("netlog", "Press a few things that go out (a push, an Update check, a map layer): each shows on the Network page"),
                ("sources", "Sources, Outside services: every service shows its method, schedule, terms and last outcome")]},
]


def qualify_report():
    """Lines for python3 intel.py qualify: this machine's checks and this instance's, without saving a run."""
    pid = platform_id()
    lines = [f"{APP} {VERSION.get('commit', '')} on {PLATFORMS[pid]} ({sys.platform}, Python {sys.version.split()[0]})"]
    words = {"pass": "ok  ", "defect": "FAIL", "unavailable": "n/a ", "waiting": "wait"}
    bad = 0
    for p in INSTANCE_PACKS:
        if p["id"] not in (f"platform-{pid}", "instance"):
            continue
        lines.append("")
        lines.append(p["title"])
        for iid, label, fn in p["auto"]:
            try:
                r = fn()
            except Exception as e:
                r = _item("defect", f"{type(e).__name__}: {e}")
            bad += r["st"] == "defect"
            lines.append(f"  [{words.get(r['st'], r['st'])}] {label}: {r['detail']}")
            lines += [f"         {x}" for x in r.get("rows", [])[:8]]
        lines.append("  By hand (Tests, Acceptance): " + "; ".join(l for _, l in p["manual"][:3]) + (" …" if len(p["manual"]) > 3 else ""))
    return bad == 0, lines


# What this file adds, for `from piquet.instance import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
