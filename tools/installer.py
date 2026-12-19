#!/usr/bin/env python3
"""Piquet's installer: a wizard that sets Piquet up from the folder it was cloned into.

Double-click "win Install.cmd" (Windows), "mac Install.command" (macOS) or "linux Install.sh" (Linux), or run
    python3 tools/installer.py           the wizard in its own window (Tkinter)
    python3 tools/installer.py --text    the same steps in the terminal
The "Uninstall" files beside them run it with --uninstall: the uninstall wizard, which closes a running Piquet, takes
out its shortcuts and how it starts, and keeps or deletes its folder and data (a backup first, unless asked not to).

It asks for shortcuts (desktop, Start menu or app menu), how Piquet starts (by hand, in the tray at sign-in, or as a
service from boot), what closing its window does, what Piquet is for (the setup's presets) and the optional programs
(its own window and tray icon, OSINT tools, git), installs those, and hands the rest to `intel.py install-choices`.
Run again it shows what is set and changes it. Standard library only: it runs before anything else is installed.
"""
import importlib.util, json, os, queue, shutil, signal, subprocess, sys, threading, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = os.path.join(ROOT, "intel.py")
PLAT = "win" if os.name == "nt" else "mac" if sys.platform == "darwin" else "linux"
PY = sys.executable
if PLAT == "win" and os.path.basename(PY).lower() == "pythonw.exe" and os.path.exists(os.path.join(os.path.dirname(PY), "python.exe")):
    PY = os.path.join(os.path.dirname(PY), "python.exe")     # the window runs with no console; its steps use python.exe, hidden
NOWIN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if PLAT == "win" else {}

USES = [("news", "Just the news", "Briefs and the HUB from the world's news, light on data. No keys and no extra tools."),
        ("all", "Everything", "Every page and feature, with every optional key and tool offered. Uses the most data."),
        ("focus", "Only what I care about", "Pick one or more below."),
        ("custom", "Custom", "Nothing is preset. Piquet's Setup shows every option for you to set.")]
FOCUS = [("war", "War and military"), ("politics", "Politics"), ("osint", "OSINT and cyber"), ("faith", "Faith"), ("local", "My area")]
STARTUP = [("none", "Only when I open it", "Piquet runs while its window or tray icon is open."),
           ("app", "In the tray when I sign in", "Piquet's window opens closed, as an icon in the tray, each time you sign in."),
           ("service", "In the background from boot", "A service keeps Piquet running with no window, even when nobody is signed in. "
                                                       "Best on a Pi or a computer other devices connect to.")]
MENU = {"win": "Start menu", "mac": "Applications folder (Launchpad)", "linux": "App menu"}[PLAT]


# ---------------------------------------------------------------- what is here
def has_mod(m):
    try:
        return importlib.util.find_spec(m) is not None
    except (ImportError, ValueError):
        return False


def tool_found(*names):
    d = os.path.expanduser("~/.local/bin")
    return any(shutil.which(n) or os.path.isfile(os.path.join(d, n + (".exe" if PLAT == "win" else ""))) for n in names)


def apt_missing(pkgs):
    """The Debian packages of pkgs that are not installed."""
    if not shutil.which("dpkg-query"):
        return []
    out = []
    for p in pkgs:
        r = subprocess.run(["dpkg-query", "-W", "-f=${Status}", p], capture_output=True, text=True)
        if "install ok installed" not in r.stdout:
            out.append(p)
    return out


def apt_has(pkg):
    r = subprocess.run(["apt-cache", "policy", pkg], capture_output=True, text=True) if shutil.which("apt-cache") else None
    return bool(r and "Candidate:" in r.stdout and "Candidate: (none)" not in r.stdout)


def window_apt():
    """On Debian, Ubuntu and Raspberry Pi OS: the system packages the window and tray need."""
    if PLAT != "linux" or not shutil.which("apt-get"):
        return []
    web = "gir1.2-webkit2-4.1" if apt_has("gir1.2-webkit2-4.1") else "gir1.2-webkit2-4.0"
    want = ["python3-gi", "python3-gi-cairo", web, "python3-pil"]
    if apt_has("gir1.2-ayatanaappindicator3-0.1"):
        want.append("gir1.2-ayatanaappindicator3-0.1")
    if not has_mod("pip"):
        want.append("python3-pip")
    return apt_missing(want)


def state():
    """What `intel.py install-choices --show` says is set now; {} when it cannot say."""
    try:
        r = subprocess.run([PY, ENTRY, "install-choices", "--show"], capture_output=True, text=True, timeout=120, cwd=ROOT, **NOWIN)
        return json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {}


def checks():
    """[(label, ok, note)] for the welcome page."""
    v = sys.version_info
    git = bool(shutil.which("git"))
    return [("Python %d.%d" % v[:2], v >= (3, 10), "" if v >= (3, 10) else "Piquet needs Python 3.10 or newer."),
            ("git", git, "" if git else "Without git Piquet runs but cannot update itself. You can add it on the Extras page."
             if PLAT in ("win", "linux") else "Without git Piquet cannot update itself: run xcode-select --install in Terminal."),
            ("Piquet's folder", os.access(ROOT, os.W_OK), ROOT)]


def extras():
    """The optional programs: [(id, label, about, installed, available)]."""
    win = has_mod("webview") and has_mod("pystray") and not window_apt()
    osint_ok = PLAT == "linux" and shutil.which("apt-get") or shutil.which("pipx") or has_mod("pip")
    out = [("window", "Piquet's own window and tray icon", "pywebview and pystray. Without them Piquet opens in your browser.", win, True),
           ("usernames", "Username search (Sherlock and Maigret)", "OSINT tools that profiles use to find a name's accounts.",
            tool_found("sherlock") and tool_found("maigret"), bool(osint_ok)),
           ("harvester", "theHarvester", "An OSINT tool that finds a domain's emails, names and hosts.",
            tool_found("theHarvester", "theharvester"), bool(osint_ok) and PLAT != "win")]
    if PLAT == "win":
        out.append(("tzdata", "World time zones", "Lets Piquet show times in any zone, not only this computer's.", has_mod("tzdata"), True))
    if PLAT != "mac":
        out.append(("git", "Git, so Piquet can update itself", "Updates come from the folder's git copy.", bool(shutil.which("git")),
                    bool(shutil.which("winget") if PLAT == "win" else shutil.which("apt-get"))))
    return out


# ---------------------------------------------------------------- doing it
class Runner:
    """Runs the install steps, sending each line said to `say`."""

    def __init__(self, say):
        self.say, self.failed = say, []

    def run(self, cmd, root=False, stdin=None):
        if root and PLAT == "linux" and os.geteuid() != 0:
            if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
                if shutil.which("pkexec"):
                    cmd = ["pkexec", *cmd]
                elif sys.stdin and sys.stdin.isatty():
                    cmd = ["sudo", *cmd]
                else:
                    self.say(f"Needs administrator rights. Run this in a terminal, then run the installer again:\n  sudo {' '.join(cmd)}")
                    return 1, ""
            else:
                cmd = ["sudo", *cmd]
        self.say("$ " + " ".join(cmd))
        try:
            p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.PIPE if stdin is not None else None,
                                 text=True, encoding="utf-8", errors="replace", **NOWIN)
        except OSError as e:
            self.say(f"Could not run it: {e}")
            return 1, ""
        if stdin is not None:
            p.stdin.write(stdin)
            p.stdin.close()
        out = []
        for line in p.stdout:
            out.append(line)
            self.say(line.rstrip())
        return p.wait(), "".join(out)

    def pip(self, *pkgs):
        base = [PY, "-m", "pip", "install", "--user", "--upgrade", *pkgs]
        if os.environ.get("VIRTUAL_ENV") or sys.prefix != sys.base_prefix:
            base.remove("--user")
        rc, out = self.run(base)
        if rc and "externally-managed" in out:
            # Debian's and Homebrew's Python keep pip out of the system: these go in this user's own folder only.
            rc, _ = self.run(base + ["--break-system-packages"])
        return rc

    def pipx(self):
        """The pipx command, installing it first when it is missing. None when it cannot be had."""
        if shutil.which("pipx"):
            return [shutil.which("pipx")]
        if PLAT == "linux" and shutil.which("apt-get"):
            if self.run(["apt-get", "install", "-y", "pipx"], root=True)[0] == 0:
                return [shutil.which("pipx") or "/usr/bin/pipx"]
            return None
        if PLAT == "mac" and shutil.which("brew"):
            if self.run(["brew", "install", "pipx"])[0] == 0:
                return [shutil.which("pipx") or "pipx"]
        if self.pip("pipx") == 0:
            return [PY, "-m", "pipx"]
        return None

    def extra(self, iid):
        self.say("")
        if iid == "window":
            pk = window_apt()
            if pk and self.run(["apt-get", "install", "-y", *pk], root=True)[0]:
                return False
            return self.pip("pywebview", "pystray") == 0
        if iid == "tzdata":
            return self.pip("tzdata") == 0
        if iid == "git":
            if PLAT == "win":
                return self.run(["winget", "install", "-e", "--id", "Git.Git", "--accept-source-agreements", "--accept-package-agreements"])[0] == 0
            return self.run(["apt-get", "install", "-y", "git"], root=True)[0] == 0
        if iid == "harvester" and PLAT == "linux" and apt_has("theharvester"):
            return self.run(["apt-get", "install", "-y", "theharvester"], root=True)[0] == 0
        px = self.pipx()
        if not px:
            self.say("pipx could not be installed, so this was left out.")
            return False
        names = ["sherlock-project", "maigret"] if iid == "usernames" else ["git+https://github.com/laramies/theHarvester.git"]
        return all(self.run([*px, "install", n])[0] == 0 for n in names)

    def all(self, ch, picks):
        """Install the extras picked, then hand the choices to Piquet. Returns whether everything worked."""
        names = {e[0]: e[1] for e in extras()}
        for i in picks:
            self.say(f"Installing {names.get(i, i)}...")
            if not self.extra(i):
                self.failed.append(names.get(i, i))
                self.say(f"{names.get(i, i)} did not install. Piquet works without it; its Setup shows how to add it later.")
        self.say("")
        self.say("Setting Piquet up...")
        rc, _ = self.run([PY, ENTRY, "install-choices"], stdin=json.dumps(ch))
        if rc:
            self.failed.append("Piquet's shortcuts and startup")
        return not self.failed


def open_piquet(startup):
    """Open Piquet in its window, detached from the installer."""
    exe = PY
    if PLAT == "win":
        w = os.path.join(os.path.dirname(PY), "pythonw.exe")
        exe = w if os.path.exists(w) else PY
    kw = {"cwd": ROOT, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if PLAT == "win":
        kw["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kw["start_new_session"] = True
    subprocess.Popen([exe, ENTRY, "app"], **kw)


def summary(ch, picks):
    names = {e[0]: e[1] for e in extras()}
    use = dict((k, l) for k, l, _ in USES)[ch["use"]["pick"]]
    if ch["use"]["pick"] == "focus":
        use += ": " + ", ".join(dict(FOCUS)[f] for f in ch["use"]["focus"])
    return [("Installed in", ROOT),
            ("Shortcuts", ", ".join(x for x, on in (("Desktop", ch["desktop"]), (MENU, ch["menu"])) if on) or "None"),
            ("Starts", dict((k, l) for k, l, _ in STARTUP)[ch["startup"]]),
            ("Closing the window", "Quits Piquet" if ch["close"] == "quit" else "Keeps it running in the tray"),
            ("Piquet is for", use),
            ("Also installs", ", ".join(names[i] for i in picks) or "Nothing more")]


# ---------------------------------------------------------------- taking it out again
SYS_UNITS = ["/etc/systemd/system/watch.service", "/etc/systemd/system/watch-update.timer", "/etc/systemd/system/watch-update.service"]


def _same(a, b):
    a, b = os.path.normcase(os.path.abspath(a)), os.path.normcase(os.path.abspath(b))
    return a == b


def running():
    """[(pid, command)]: the copies of Piquet running from this folder (its server, window or tray), not this one."""
    me, out = os.getpid(), []
    if PLAT == "linux":
        for d in os.listdir("/proc"):
            if not d.isdigit() or int(d) == me:
                continue
            try:
                args = open(f"/proc/{d}/cmdline", "rb").read().decode("utf-8", "replace").split("\0")
                cwd = os.readlink(f"/proc/{d}/cwd")
            except OSError:
                continue
            ent = next((a for a in args[1:3] if os.path.basename(a) == "intel.py"), None)
            if ent and _same(os.path.join(cwd, ent), ENTRY):
                out.append((int(d), " ".join(a for a in args if a)))
        return out
    if PLAT == "mac":
        r = subprocess.run(["ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True)
        for line in r.stdout.splitlines():
            pid, _, cmd = line.strip().partition(" ")
            if not pid.isdigit() or int(pid) == me or "intel.py" not in cmd:
                continue
            if ENTRY in cmd:
                out.append((int(pid), cmd))
                continue
            c = subprocess.run(["lsof", "-a", "-d", "cwd", "-p", pid, "-Fn"], capture_output=True, text=True).stdout
            if any(l[1:] and _same(l[1:], ROOT) for l in c.splitlines() if l.startswith("n")):
                out.append((int(pid), cmd))
        return out
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*intel.py*' } | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, **NOWIN)
    for line in r.stdout.splitlines():
        pid, _, cmd = line.strip().partition("\t")
        if pid.isdigit() and int(pid) != me and os.path.normcase(ENTRY) in os.path.normcase(cmd):
            out.append((int(pid), cmd))
    return out


def stop_running(say):
    """Close every copy of Piquet running from this folder. Returns the ones still running."""
    procs = running()
    for pid, cmd in procs:
        say(f"Closing Piquet ({pid}): {cmd[:120]}")
        try:
            if PLAT == "win":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, **NOWIN)
            else:
                os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(40):
        left = {p for p, _ in running()} & {p for p, _ in procs}
        if not left:
            return []
        time.sleep(0.25)
    if PLAT != "win":
        for pid in left:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(1)
    return sorted({p for p, _ in running()})


def data_size():
    n = 0
    for d, _, files in os.walk(os.path.join(ROOT, "data")):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return n


def removable():
    """The optional programs found here that the uninstaller can take out: [(id, label, about)]. None is ticked
    for you: other programs may use them too."""
    out = []
    if has_mod("webview") or has_mod("pystray"):
        out.append(("window", "Piquet's window and tray icon (pywebview, pystray)", "Python packages, removed with pip."))
    px = shutil.which("pipx")
    if px:
        have = subprocess.run([px, "list", "--short"], capture_output=True, text=True).stdout.lower()
        if "sherlock-project" in have or "maigret" in have:
            out.append(("usernames", "Sherlock and Maigret", "Username search tools, removed with pipx."))
        if "theharvester" in have:
            out.append(("harvester", "theHarvester", "Removed with pipx."))
    return out


def uninstall_found():
    """What the uninstaller finds here, for its first page: [(label, here)]."""
    cur = state()
    sys_units = [f for f in SYS_UNITS if os.path.exists(f)] if PLAT == "linux" else []
    return [("Shortcuts", ", ".join(x for x, on in (("Desktop", cur.get("desktop")), (MENU, cur.get("menu"))) if on) or "None found"),
            ("Starts", {"service": "As a service from boot", "app": "In the tray at sign-in"}.get(cur.get("startup"), "Only when opened")
             + (" (and the machine's own service)" if sys_units else "")),
            ("Running now", f"Yes, {len(running())} program(s): they are closed first" if running() else "No"),
            ("Data", f"{data_size() / 1e6:.0f} MB in {os.path.join(ROOT, 'data')}"),
            ("Folder", ROOT)]


def remove_folder():
    """Delete Piquet's folder. On Windows a folder in use cannot go, so a hidden command deletes it a few seconds
    after this program has closed."""
    if PLAT == "win":
        subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{ROOT}"', cwd=os.environ.get("TEMP") or os.path.expanduser("~"),
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    os.chdir(os.path.expanduser("~"))
    shutil.rmtree(ROOT, ignore_errors=True)
    return not os.path.exists(ROOT)


def uninstall_summary(u, names=None):
    names = names or {i: l for i, l, _ in removable()}
    return [("Takes out", "Piquet's shortcuts, its start at sign-in or boot, and its update timer"),
            ("Piquet's folder", "Deleted, with all of Piquet's data" if u["folder"] == "delete" else "Kept, with your data, so you can install again from it"),
            ("Backup first", ("Yes, a zip beside the folder: " + os.path.dirname(ROOT)) if u["folder"] == "delete" and u["backup"] else "No"),
            ("Also removes", ", ".join(names.get(i, i) for i in u["extras"]) or "Nothing more")]


def _uninstall(self, u):
    """Take Piquet out as u says ({"folder": "keep"|"delete", "backup": bool, "extras": [...]}). The folder itself is
    deleted afterwards by remove_folder(), once the wizard is done with it. Returns whether everything worked."""
    say = self.say
    say("Taking out Piquet's shortcuts and how it starts...")
    if self.run([PY, ENTRY, "uninstall"])[0]:
        self.failed.append("Piquet's shortcuts and startup")
    units = [f for f in SYS_UNITS if os.path.exists(f)] if PLAT == "linux" else []
    if units:
        say("")
        say("Taking out the machine's own service (needs administrator rights)...")
        names = [os.path.basename(f) for f in units]
        if self.run(["systemctl", "disable", "--now", *names], root=True)[0] or self.run(["rm", "-f", *units], root=True)[0]:
            self.failed.append("the machine's service (" + ", ".join(names) + ")")
        else:
            self.run(["systemctl", "daemon-reload"], root=True)
    say("")
    left = stop_running(say)
    if left:
        self.failed.append("closing Piquet (still running: " + ", ".join(map(str, left)) + ")")
    if u["folder"] == "delete":
        if u["backup"]:
            say("")
            say("Saving a backup of your settings and data...")
            if self.run([PY, ENTRY, "backup", os.path.dirname(ROOT)])[0]:
                self.failed.append("the backup")
                say("The backup did not work, so Piquet's folder is kept.")
                u["folder"] = "keep"
        if u["folder"] == "delete" and left:
            say("Piquet is still running, so its folder is kept.")
            u["folder"] = "keep"
    for i in u["extras"]:
        say("")
        if i == "window":
            cmd = [PY, "-m", "pip", "uninstall", "-y", "pywebview", "pystray"]
            rc, out = self.run(cmd)
            if rc and "externally-managed" in out:
                rc, _ = self.run(cmd + ["--break-system-packages"])
        else:
            rc = max(self.run([shutil.which("pipx") or "pipx", "uninstall", n])[0]
                     for n in (["sherlock-project", "maigret"] if i == "usernames" else ["theHarvester"]))
        if rc:
            self.failed.append({"window": "the window and tray packages", "usernames": "Sherlock and Maigret"}.get(i, "theHarvester"))
    return not self.failed


Runner.uninstall = _uninstall


# ---------------------------------------------------------------- the wizard's window
def shell(title, names):
    """The window both wizards share: a step rail on the left, the page's head and body, Cancel, Back and Next."""
    import tkinter as tk
    from tkinter import ttk

    INK, MUTED, ACC, BG, RAIL = "#0F172A", "#475569", "#1D4ED8", "#F8FAFC", "#E2E8F0"
    root = tk.Tk(className="Piquet")
    root.title(title)
    root.geometry("820x560")
    root.minsize(760, 520)
    root.configure(bg=BG)
    try:
        ico = tk.PhotoImage(file=os.path.join(ROOT, "web", "icon-512.png"))
        root.iconphoto(True, ico)
        logo = ico.subsample(8, 8)
    except tk.TclError:
        logo = None
    st = ttk.Style(root)
    if "clam" in st.theme_names():
        st.theme_use("clam")
    base = ("Segoe UI", 10) if PLAT == "win" else ("Helvetica", 12) if PLAT == "mac" else ("DejaVu Sans", 10)
    st.configure(".", background=BG, foreground=INK, font=base)
    st.configure("H.TLabel", font=(base[0], base[1] + 8, "bold"))
    st.configure("M.TLabel", foreground=MUTED)
    st.configure("Rail.TFrame", background=RAIL)
    st.configure("Rail.TLabel", background=RAIL, foreground=MUTED)
    st.configure("RailOn.TLabel", background=RAIL, foreground=ACC, font=(base[0], base[1], "bold"))
    st.configure("Accent.TButton", foreground="white", background=ACC)
    st.map("Accent.TButton", background=[("active", "#1E40AF"), ("disabled", "#94A3B8")])

    rail = ttk.Frame(root, style="Rail.TFrame", padding=(18, 22), width=200)
    rail.pack(side="left", fill="y")
    rail.pack_propagate(False)
    if logo:
        tk.Label(rail, image=logo, bg=RAIL).pack(anchor="w", pady=(0, 6))
    ttk.Label(rail, text="Piquet", style="Rail.TLabel", font=(base[0], base[1] + 6, "bold")).pack(anchor="w", pady=(0, 18))
    rl = [ttk.Label(rail, text=n, style="Rail.TLabel") for n in names]
    for x in rl:
        x.pack(anchor="w", pady=3)
    right = ttk.Frame(root, padding=(28, 24, 28, 16))
    right.pack(side="left", fill="both", expand=True)
    head = ttk.Label(right, style="H.TLabel")
    head.pack(anchor="w")
    body = ttk.Frame(right)
    body.pack(fill="both", expand=True, pady=(14, 8))
    foot = ttk.Frame(right)
    foot.pack(fill="x")
    bcancel = ttk.Button(foot, text="Cancel", command=root.destroy)
    bcancel.pack(side="left")
    bnext = ttk.Button(foot, text="Next", style="Accent.TButton")
    bnext.pack(side="right")
    bback = ttk.Button(foot, text="Back")
    bback.pack(side="right", padx=8)

    def step(i, heading):
        for k, x in enumerate(rl):
            x.configure(style="RailOn.TLabel" if k == i else "Rail.TLabel")
        for w in body.winfo_children():
            w.destroy()
        head.configure(text=heading)

    def para(t, style="M.TLabel", **kw):
        w = ttk.Label(body, text=t, style=style, wraplength=520, justify="left")
        w.pack(anchor="w", **({"pady": (0, 10)} | kw))
        return w

    def radio(var, val, label, about):
        f = ttk.Frame(body)
        f.pack(anchor="w", fill="x", pady=4)
        ttk.Radiobutton(f, text=label, variable=var, value=val).pack(anchor="w")
        if about:
            ttk.Label(f, text=about, style="M.TLabel", wraplength=490, justify="left").pack(anchor="w", padx=(24, 0))

    def mark(label, ok, note=""):
        f = ttk.Frame(body)
        f.pack(anchor="w", fill="x", pady=3)
        ttk.Label(f, text="✓" if ok else "!", foreground="#15803D" if ok else "#B45309", font=(base[0], base[1] + 2, "bold"), width=2).pack(side="left")
        ttk.Label(f, text=label).pack(side="left")
        if note:
            ttk.Label(f, text="  " + note, style="M.TLabel", wraplength=420, justify="left").pack(side="left")

    def table(rows):
        g = ttk.Frame(body)
        g.pack(anchor="w", fill="x")
        for r, (k, v) in enumerate(rows):
            ttk.Label(g, text=k, style="M.TLabel").grid(row=r, column=0, sticky="nw", padx=(0, 18), pady=3)
            ttk.Label(g, text=v, wraplength=380, justify="left").grid(row=r, column=1, sticky="w", pady=3)

    def runlog(work, done):
        """Run work(say) on a thread, its lines in a log pane; done(result) on the window's thread at the end."""
        q = queue.Queue()
        pb = ttk.Progressbar(body, mode="indeterminate")
        pb.pack(fill="x", pady=(0, 10))
        pb.start(12)
        t = tk.Text(body, height=16, wrap="word", font=("Consolas", 9) if PLAT == "win" else ("Menlo", 11) if PLAT == "mac" else ("DejaVu Sans Mono", 9),
                    bg="#0F172A", fg="#E2E8F0", relief="flat", padx=8, pady=6)
        t.pack(fill="both", expand=True)
        threading.Thread(target=lambda: q.put(("done", work(q.put))), daemon=True).start()

        def drain():
            try:
                while True:
                    m = q.get_nowait()
                    if isinstance(m, tuple):
                        pb.stop()
                        done(m[1])
                        return
                    t.insert("end", m + "\n")
                    t.see("end")
            except queue.Empty:
                pass
            root.after(80, drain)
        drain()

    return types.SimpleNamespace(tk=tk, ttk=ttk, root=root, body=body, base=base, bnext=bnext, bback=bback, bcancel=bcancel,
                                 step=step, para=para, radio=radio, mark=mark, table=table, runlog=runlog)


# ---------------------------------------------------------------- the install wizard in a window
def gui(cur):
    names = ["Welcome", "Shortcuts", "Starting Piquet", "What Piquet is for", "Extras", "Ready", "Installing", "Done"]
    W = shell("Install Piquet", names)
    tk, ttk, root, body, bnext, bback, bcancel, para, radio = W.tk, W.ttk, W.root, W.body, W.bnext, W.bback, W.bcancel, W.para, W.radio

    ch = {"desktop": cur.get("desktop", True) if cur else True, "menu": cur.get("menu", True) if cur else True,
          "startup": (cur or {}).get("startup", "none"), "close": (cur or {}).get("close", "tray")}
    cur = cur or {}
    use0 = cur.get("use") or {"pick": "news", "focus": []}
    V = {"desktop": tk.BooleanVar(value=ch["desktop"]), "menu": tk.BooleanVar(value=ch["menu"]),
         "startup": tk.StringVar(value=ch["startup"]), "close": tk.StringVar(value=ch["close"]),
         "pick": tk.StringVar(value=use0["pick"]), "open": tk.BooleanVar(value=True)}
    FV = {k: tk.BooleanVar(value=k in (use0.get("focus") or [])) for k, _ in FOCUS}
    EX = extras()
    XV = {}
    at = {"i": 0, "busy": False, "ok": None}

    def choices():
        return {"desktop": V["desktop"].get(), "menu": V["menu"].get(), "startup": V["startup"].get(), "close": V["close"].get(),
                "use": {"pick": V["pick"].get(), "focus": [k for k, v in FV.items() if v.get()] if V["pick"].get() == "focus" else []}}

    def picks():
        return [i for i, v in XV.items() if v.get()]

    def show():
        i = at["i"]
        W.step(i, {0: "Install Piquet"}.get(i, names[i]))
        bback.configure(state="normal" if 0 < i < 6 else "disabled")
        bnext.configure(text={5: "Install", 7: "Finish"}.get(i, "Next"), state="normal")
        bcancel.configure(state="disabled" if i >= 6 else "normal")
        PAGES[i]()

    def p_welcome():
        para("This sets Piquet up on this computer from the folder it was downloaded to. It adds shortcuts, sets how Piquet starts, "
             "and installs the programs you pick. Piquet's own Setup opens afterwards for the rest.", style="TLabel")
        if cur.get("use"):
            para("Piquet is already set up here. The next pages show what is set now; change anything and press Install.")
        for label, ok, note in checks():
            W.mark(label, ok, note)
        if sys.version_info < (3, 10):
            bnext.configure(state="disabled")

    def p_shortcuts():
        para("Where you want a Piquet icon to open it from.")
        ttk.Checkbutton(body, text="Desktop icon", variable=V["desktop"]).pack(anchor="w", pady=4)
        ttk.Checkbutton(body, text=MENU, variable=V["menu"]).pack(anchor="w", pady=4)

    def p_startup():
        para("How Piquet starts.")
        for k, l, a in STARTUP:
            radio(V["startup"], k, l, a)
        ttk.Separator(body).pack(fill="x", pady=12)
        para("When you close Piquet's window:")
        radio(V["close"], "tray", "Keep Piquet running in the tray", "It keeps pulling the news; the tray icon opens it again.")
        radio(V["close"], "quit", "Quit Piquet", "")

    def p_use():
        para("Pick what you want from Piquet. Its Setup is filled in to match, and you can change any of it later.")
        for k, l, a in USES:
            radio(V["pick"], k, l, a)
            if k == "focus":
                ff = ttk.Frame(body, padding=(24, 0, 0, 4))
                ff.pack(anchor="w", fill="x")
        for k, l in FOCUS:
            ttk.Checkbutton(ff, text=l, variable=FV[k]).pack(side="left", padx=(0, 12))

        def sync(*_):
            for w in ff.winfo_children():
                w.configure(state="normal" if V["pick"].get() == "focus" else "disabled")
        V["pick"].trace_add("write", sync)
        sync()

    def p_extras():
        para("Optional programs. Piquet works without any of them.")
        osint = V["pick"].get() == "all" or (V["pick"].get() == "focus" and FV["osint"].get())
        for iid, label, about, have, avail in EX:
            if iid not in XV:
                XV[iid] = tk.BooleanVar(value=not have and avail and (iid in ("window", "tzdata", "git") or osint))
            f = ttk.Frame(body)
            f.pack(anchor="w", fill="x", pady=4)
            cb = ttk.Checkbutton(f, text=label + ("  (installed)" if have else ""), variable=XV[iid])
            cb.pack(anchor="w")
            if have or not avail:
                XV[iid].set(False)
                cb.configure(state="disabled")
            ttk.Label(f, text=about if avail else about + " Not available here.", style="M.TLabel", wraplength=490, justify="left").pack(anchor="w", padx=(24, 0))

    def p_ready():
        para("Piquet will be set up like this:")
        W.table(summary(choices(), picks()))
        if PLAT == "linux" and (any(i in picks() for i in ("window", "git", "usernames", "harvester"))):
            para("Some of these need administrator rights: your password may be asked for.", pady=(14, 0))

    def p_installing():
        bnext.configure(state="disabled")
        bback.configure(state="disabled")
        ch, pk = choices(), picks()

        def done(ok):
            at["ok"] = ok
            bnext.configure(state="normal")
        W.runlog(lambda say: Runner(say).all(ch, pk), done)

    def p_done():
        if at["ok"]:
            para("Piquet is set up.", style="TLabel")
        else:
            para("Piquet is set up, but some parts did not install. The log on the last page said what; Piquet's Setup shows how to add them later.", style="TLabel")
        para("When Piquet opens, its Setup takes you through the rest: your area, how much internet to use, access from your phone and the "
             "optional data. Nothing is pulled until you press Start Piquet at its end.")
        ttk.Checkbutton(body, text="Open Piquet now", variable=V["open"]).pack(anchor="w", pady=8)

    PAGES = [p_welcome, p_shortcuts, p_startup, p_use, p_extras, p_ready, p_installing, p_done]

    def nxt():
        i = at["i"]
        if i == 3 and V["pick"].get() == "focus" and not any(v.get() for v in FV.values()):
            from tkinter import messagebox
            messagebox.showinfo("Install Piquet", "Tick at least one thing you care about, or pick another choice.")
            return
        if i == 6 and at["ok"] is None:
            return
        if i == 7:
            if V["open"].get():
                open_piquet(V["startup"].get())
            root.destroy()
            return
        at["i"] += 1
        show()

    def back():
        if 0 < at["i"] < 6:
            at["i"] -= 1
            show()
    bnext.configure(command=nxt)
    bback.configure(command=back)
    root.bind("<Return>", lambda _: nxt() if str(bnext["state"]) == "normal" else None)
    root.protocol("WM_DELETE_WINDOW", lambda: None if 6 <= at["i"] and at["ok"] is None else root.destroy())
    show()
    root.mainloop()


# ---------------------------------------------------------------- the same steps in a terminal
def text(cur):
    def ask(q, opts, default):
        print()
        print(q)
        for n, (k, l, *a) in enumerate(opts, 1):
            print(f"  {n}. {l}" + (f"  ({a[0]})" if a and a[0] else "") + ("   <-" if k == default else ""))
        while True:
            r = input(f"Choose 1-{len(opts)} [{[o[0] for o in opts].index(default) + 1}]: ").strip()
            if not r:
                return default
            if r.isdigit() and 1 <= int(r) <= len(opts):
                return opts[int(r) - 1][0]

    def yes(q, d):
        r = input(f"{q} [{'Y/n' if d else 'y/N'}]: ").strip().lower()
        return d if not r else r.startswith("y")

    print("Install Piquet\n")
    print(f"This sets Piquet up on this computer from {ROOT}.")
    for label, ok, note in checks():
        print(f"  {'ok' if ok else '!!'}  {label}" + (f": {note}" if note and not ok else ""))
    if sys.version_info < (3, 10):
        sys.exit("Piquet needs Python 3.10 or newer.")
    cur = cur or {}
    print("\nShortcuts")
    ch = {"desktop": yes("  A desktop icon?", cur.get("desktop", True)), "menu": yes(f"  In the {MENU}?", cur.get("menu", True))}
    ch["startup"] = ask("How Piquet starts:", STARTUP, cur.get("startup", "none"))
    ch["close"] = ask("When you close Piquet's window:", [("tray", "Keep it running in the tray"), ("quit", "Quit Piquet")], cur.get("close", "tray"))
    u0 = cur.get("use") or {"pick": "news", "focus": []}
    pick = ask("What Piquet is for:", USES, u0["pick"])
    focus = []
    while pick == "focus" and not focus:
        print("Which ones? Numbers with spaces between:", "  ".join(f"{n}. {l}" for n, (_, l) in enumerate(FOCUS, 1)))
        focus = [FOCUS[int(x) - 1][0] for x in input("> ").split() if x.isdigit() and 1 <= int(x) <= len(FOCUS)]
    ch["use"] = {"pick": pick, "focus": focus}
    osint = pick == "all" or "osint" in focus
    print("\nOptional programs (Piquet works without them)")
    pk = [iid for iid, label, about, have, avail in extras()
          if avail and not have and yes(f"  {label}: {about}", iid in ("window", "tzdata", "git") or osint)]
    print()
    for k, v in summary(ch, pk):
        print(f"  {k}: {v}")
    if not yes("\nInstall?", True):
        sys.exit("Nothing changed.")
    ok = Runner(print).all(ch, pk)
    print("\nPiquet is set up." if ok else "\nPiquet is set up, but some parts did not install (see above).")
    print("When Piquet opens, its Setup takes you through the rest. Nothing is pulled until you press Start Piquet.")
    if yes("Open Piquet now?", True):
        open_piquet(ch["startup"])


# ---------------------------------------------------------------- the uninstall wizard
def ugui():
    names = ["Welcome", "Your data", "Extras", "Ready", "Removing", "Done"]
    W = shell("Uninstall Piquet", names)
    tk, ttk, body, bnext, bback, bcancel, para = W.tk, W.ttk, W.body, W.bnext, W.bback, W.bcancel, W.para
    V = {"folder": tk.StringVar(value="keep"), "backup": tk.BooleanVar(value=True)}
    RX = removable()
    XV = {i: tk.BooleanVar(value=False) for i, _, _ in RX}
    at = {"i": 0, "ok": None, "u": None}

    def choices():
        return {"folder": V["folder"].get(), "backup": V["backup"].get(), "extras": [i for i, v in XV.items() if v.get()]}

    def show():
        i = at["i"]
        W.step(i, {0: "Uninstall Piquet"}.get(i, names[i]))
        bback.configure(state="normal" if 0 < i < 4 else "disabled")
        bnext.configure(text={3: "Uninstall", 5: "Finish"}.get(i, "Next"), state="normal")
        bcancel.configure(state="disabled" if i >= 4 else "normal")
        PAGES[i]()

    def p_welcome():
        para("This takes Piquet off this computer. You pick what happens to your data on the next page.", style="TLabel")
        W.table(uninstall_found())

    def p_data():
        para("What happens to Piquet's folder and the data in it (your settings, saved news, editions and maps).")
        W.radio(V["folder"], "keep", "Keep the folder and my data", "Piquet stops starting and its shortcuts go. Double-click the installer in the folder to set it up again.")
        W.radio(V["folder"], "delete", "Delete the folder and all of Piquet's data", ROOT)
        cb = ttk.Checkbutton(body, text="Save a backup of my settings and data first", variable=V["backup"])
        cb.pack(anchor="w", padx=(24, 0), pady=(6, 0))
        lb = ttk.Label(body, text=f"A zip in {os.path.dirname(ROOT)}. Restore it into a new copy with: python3 intel.py restore FILE",
                       style="M.TLabel", wraplength=470, justify="left")
        lb.pack(anchor="w", padx=(48, 0))

        def sync(*_):
            cb.configure(state="normal" if V["folder"].get() == "delete" else "disabled")
        V["folder"].trace_add("write", sync)
        sync()

    def p_extras():
        if not RX:
            para("None of the optional programs Piquet's installer adds were found here. Press Next.")
            return
        para("Optional programs the installer can add. Other programs may use them too, so none is ticked.")
        for i, label, about in RX:
            f = ttk.Frame(body)
            f.pack(anchor="w", fill="x", pady=4)
            ttk.Checkbutton(f, text=label, variable=XV[i]).pack(anchor="w")
            ttk.Label(f, text=about, style="M.TLabel", wraplength=490, justify="left").pack(anchor="w", padx=(24, 0))

    def p_ready():
        para("Piquet will be taken out like this:")
        W.table(uninstall_summary(choices(), {i: l for i, l, _ in RX}))
        if choices()["folder"] == "delete" and not choices()["backup"]:
            para("No backup: your data cannot be brought back.", style="TLabel", pady=(14, 0))

    def p_removing():
        bnext.configure(state="disabled")
        bback.configure(state="disabled")
        u = at["u"] = choices()

        def work(say):
            ok = Runner(say).uninstall(u)
            if u["folder"] == "delete" and PLAT != "win":
                say("")
                say(f"Deleting {ROOT}...")
                if not remove_folder():
                    say("Some of the folder could not be deleted: delete what is left by hand.")
                    ok = False
            return ok

        def done(ok):
            at["ok"] = ok
            bnext.configure(state="normal")
        W.runlog(work, done)

    def p_done():
        u = at["u"]
        para("Piquet is uninstalled." if at["ok"] else "Piquet is uninstalled, but some parts did not come out. The log on the last page said what.", style="TLabel")
        if u["folder"] == "delete":
            para("Piquet's folder is deleted when you press Finish." if PLAT == "win" else "Piquet's folder is deleted.")
        else:
            para(f"Your data is kept in {ROOT}. Delete that folder when you no longer want it, or double-click the installer there to set Piquet up again.")

    PAGES = [p_welcome, p_data, p_extras, p_ready, p_removing, p_done]

    def nxt():
        i = at["i"]
        if i == 4 and at["ok"] is None:
            return
        if i == 5:
            W.root.destroy()
            if at["u"]["folder"] == "delete" and PLAT == "win":
                remove_folder()
            return
        at["i"] += 1
        show()

    def back():
        if 0 < at["i"] < 4:
            at["i"] -= 1
            show()
    bnext.configure(command=nxt)
    bback.configure(command=back)
    W.root.bind("<Return>", lambda _: nxt() if str(bnext["state"]) == "normal" else None)
    W.root.protocol("WM_DELETE_WINDOW", lambda: None if 4 <= at["i"] and at["ok"] is None else W.root.destroy())
    show()
    W.root.mainloop()


def utext():
    def yes(q, d):
        r = input(f"{q} [{'Y/n' if d else 'y/N'}]: ").strip().lower()
        return d if not r else r.startswith("y")

    print("Uninstall Piquet\n")
    for k, v in uninstall_found():
        print(f"  {k}: {v}")
    print("\nWhat happens to Piquet's folder and your data:")
    print("  1. Keep the folder and my data   <-")
    print("  2. Delete the folder and all of Piquet's data")
    u = {"folder": "delete" if input("Choose 1-2 [1]: ").strip() == "2" else "keep", "backup": False, "extras": []}
    if u["folder"] == "delete":
        u["backup"] = yes(f"  Save a backup zip in {os.path.dirname(ROOT)} first?", True)
    rx = removable()
    if rx:
        print("\nOptional programs (other programs may use them too)")
        u["extras"] = [i for i, label, about in rx if yes(f"  Remove {label}?", False)]
    print()
    for k, v in uninstall_summary(u, {i: l for i, l, _ in rx}):
        print(f"  {k}: {v}")
    if u["folder"] == "delete" and input(f"\nThis deletes {ROOT}. Type DELETE to go on: ").strip() != "DELETE":
        sys.exit("Nothing changed.")
    if u["folder"] == "keep" and not yes("\nUninstall?", True):
        sys.exit("Nothing changed.")
    ok = Runner(print).uninstall(u)
    if u["folder"] == "delete":
        print(f"\nDeleting {ROOT}...")
        ok = remove_folder() and ok
    print("\nPiquet is uninstalled." if ok else "\nPiquet is uninstalled, but some parts did not come out (see above).")
    if u["folder"] == "keep":
        print(f"Your data is kept in {ROOT}.")


def main():
    if not os.path.exists(ENTRY):
        sys.exit(f"intel.py is not in {ROOT}: run the installer from Piquet's folder.")
    un = "--uninstall" in sys.argv[1:]
    cur = {} if un else state()
    if cur and not cur.get("use"):
        # Never run through this installer: shortcuts are offered, and a service or sign-in start already set stays.
        cur = {"desktop": True, "menu": True, "startup": cur.get("startup", "none"), "close": cur.get("close", "tray"), "use": None}
    if "--text" not in sys.argv[1:]:
        try:
            import tkinter
            tkinter.Tk().destroy()
        except Exception:
            print("No window here (Tkinter is missing or there is no display): this runs in the terminal.")
        else:
            return ugui() if un else gui(cur)
    utext() if un else text(cur)


if __name__ == "__main__":
    main()
