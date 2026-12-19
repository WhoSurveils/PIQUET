"""Piquet as a desktop app: its own window and a tray icon around the same server.

`intel.py app` opens Piquet in a window of its own (pywebview: WebKitGTK on Linux, WebView2 on Windows, WebKit on
macOS) with no tabs or address bar, and puts an icon in the system tray (pystray) with Open Piquet, Pause or Resume
pulls, Status, Where it connects and Quit. Closing the window keeps Piquet running; Quit stops it.

The first run asks where it connects: Piquet on this computer (started here unless one already runs, as a service
does), or another Piquet such as the Pi, by its address, its own pages asking for the access key. The answer is kept
in app.json in the data folder.

Both libraries are optional: without them `intel.py app` says what to install and opens Piquet in the browser.
"""
import html, json, os, re, socket, sys, threading, time, webbrowser

from piquet.core import *  # noqa: F401,F403

_SHARED = set(globals())

APP_CFG = os.path.join(DATA, "app.json")
APP_URL_RX = re.compile(r"https?://[A-Za-z0-9.\-\[\]:]+(:\d{1,5})?/?")
APP_ICON = os.path.join(ROOT, "web", "icon-512.png")
APP_NEEDS = ("Piquet's window needs pywebview and pystray: "
             f'"{sys.executable}" -m pip install pywebview pystray. '
             "On Linux also the system's WebKit: sudo apt install python3-gi gir1.2-webkit2-4.0 (or 4.1), "
             "and for the tray icon gir1.2-ayatanaappindicator3-0.1.")


def app_cfg():
    """{"mode": "local" | "remote", "url": ..., "close": "quit" when closing the window quits}; {} before the first
    run's choice."""
    try:
        with open(APP_CFG, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        return {}
    close = {"close": "quit"} if c.get("close") == "quit" else {}
    if c.get("mode") == "local":
        return {"mode": "local", **close}
    if c.get("mode") == "remote" and APP_URL_RX.fullmatch(str(c.get("url") or "")):
        return {"mode": "remote", "url": c["url"].rstrip("/"), **close}
    return {}


def app_cfg_save(mode, url=""):
    """Keep where the app connects. ValueError for an address that is not http(s)://host[:port]."""
    url = str(url or "").strip().rstrip("/")
    if mode == "remote":
        if not re.match(r"https?://", url):
            url = "http://" + url
        if not APP_URL_RX.fullmatch(url):
            raise ValueError("That is not an address like http://192.168.1.20:8787")
        c = {"mode": "remote", "url": url}
    elif mode == "local":
        c = {"mode": "local"}
    else:
        raise ValueError("Pick this computer or another Piquet.")
    if app_cfg().get("close") == "quit":
        c["close"] = "quit"
    os.makedirs(DATA, exist_ok=True)
    with open(APP_CFG + ".tmp", "w", encoding="utf-8") as f:
        json.dump(c, f)
    os.replace(APP_CFG + ".tmp", APP_CFG)
    return c


def app_set_close(close):
    """What closing the window does: "tray" keeps Piquet running in the tray, "quit" stops the app."""
    c = app_cfg()
    if not c:
        raise ValueError("Pick where it connects first.")
    c.pop("close", None)
    if close == "quit":
        c["close"] = "quit"
    with open(APP_CFG + ".tmp", "w", encoding="utf-8") as f:
        json.dump(c, f)
    os.replace(APP_CFG + ".tmp", APP_CFG)
    return c


def app_local_url():
    return f"http://localhost:{CFG.get('port', 8787)}"


def app_port_open(port=None, wait=0.0):
    """Whether something answers on this computer's Piquet port, waiting up to wait seconds for it."""
    port = port or CFG.get("port", 8787)
    end = time.time() + wait
    while True:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=.5):
                return True
        except OSError:
            if time.time() >= end:
                return False
            time.sleep(.25)


APP_CHOOSER = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Piquet</title><style>
body{margin:0;font:15px/1.45 system-ui,sans-serif;background:#10151D;color:#EEF1F5;display:grid;place-items:center;min-height:100vh}
main{width:min(460px,92vw)}h1{font:800 26px/1.1 system-ui;letter-spacing:.06em;margin:0 0 18px}
button{display:block;width:100%;margin:0 0 10px;padding:14px 16px;border:1px solid #3B4A5E;border-radius:10px;background:#1B2430;color:inherit;font:inherit;text-align:left;cursor:pointer}
button b{display:block;font-size:16px}button:hover{border-color:#E8A87C}#url{width:100%;box-sizing:border-box;margin:8px 0 0;padding:9px 10px;border-radius:8px;border:1px solid #3B4A5E;background:#0B0F15;color:inherit;font:inherit}
p.err{color:#FF8A80;min-height:1.4em;margin:6px 0 0}main[hidden],[hidden]{display:none}h2{font:700 15px system-ui;letter-spacing:.08em;text-transform:uppercase;color:#A3ADBC;margin:0 0 12px}
label.opt input{margin:0;width:18px;height:18px;accent-color:#E8A87C}label.opt{display:flex;gap:10px;align-items:center;margin:0 0 10px;padding:10px 12px;border:1px solid #3B4A5E;border-radius:10px;background:#1B2430;cursor:pointer}#closeq p{margin:14px 0 8px;color:#A3ADBC}</style></head><body><main><h1>PIQUET</h1>
<button id="loc"><b>On this computer</b>Piquet runs here, in this window.</button>
<button id="rem"><b>Another Piquet</b>Its address, such as http://192.168.1.20:8787<input id="url" placeholder="http://" autocomplete="off"></button>
<p class="err" id="err"></p></main>
<main id="set" hidden><h1>PIQUET</h1><h2>This app</h2>
<label class="opt"><input type="checkbox" id="auto"> Open at sign-in</label>
<div id="closeq"><p>Closing the window</p><label class="opt"><input type="radio" name="close" value="tray" checked> keeps Piquet running in the tray</label>
<label class="opt"><input type="radio" name="close" value="quit"> quits the app</label></div>
<button id="cont"><b>Continue</b>The tour sets up the rest.</button><p class="err" id="err2"></p></main><script>
const $ = id => document.getElementById(id);
const go = (m, u) => window.pywebview.api.pick(m, u).then(r => {
  if (r.error) { $("err").textContent = r.error; return; }
  document.querySelector("main").hidden = true; $("set").hidden = false; $("auto").checked = !!r.autostart;
  $("closeq").hidden = !r.tray;
  $("cont").onclick = () => window.pywebview.api.settings($("auto").checked, (document.querySelector("input[name=close]:checked") || {}).value || "tray")
    .then(x => { if (x.error) $("err2").textContent = x.error; else location.href = r.url; });
});
document.getElementById("loc").onclick = () => go("local", "");
document.getElementById("rem").onclick = e => { const u = document.getElementById("url"); if (e.target === u) return; if (!u.value.trim()) { u.focus(); return; } go("remote", u.value); };
document.getElementById("url").onkeydown = e => { if (e.key === "Enter") go("remote", e.target.value); };
</script></body></html>"""


class AppApi:
    """What the first run's page can ask of the app."""

    def __init__(self, start_local):
        self._start = start_local

    def pick(self, mode, url=""):
        try:
            c = app_cfg_save(mode, url)
        except ValueError as e:
            return {"error": str(e)}
        return {"url": app_open(c, self._start), "tray": app_tray_ok(), "autostart": app_autostart(), "close": c.get("close", "tray")}

    def settings(self, autostart, close):
        """The first run's second page: open at sign-in, and what closing the window does."""
        try:
            app_autostart(bool(autostart))
            app_set_close("quit" if close == "quit" else "tray")
        except (ValueError, OSError) as e:
            return {"error": str(e)}
        return {"ok": True}


APP_STATE = {"started": False, "window": None, "icon": None, "quit": False}


APP_TRAY_OK = []


def app_tray_ok():
    """Whether a tray icon can be shown: pystray imports only when the system has a tray it can use (on Linux the
    AppIndicator library), else it raises. Tried once."""
    if not APP_TRAY_OK:
        try:
            import pystray  # noqa: F401
            from PIL import Image  # noqa: F401
            APP_TRAY_OK.append(True)
        except Exception:
            APP_TRAY_OK.append(False)
    return APP_TRAY_OK[0]


def app_ready():
    """Which of the window's libraries this Python has, and whether its tray works here."""
    import importlib.util as iu
    return {"window": iu.find_spec("webview") is not None, "tray": app_tray_ok()}


def app_plat():
    return "win" if WINDOWS else "mac" if sys.platform == "darwin" else "linux"


def app_pythonw():
    """The Python that runs the app without a console window: pythonw.exe beside python.exe on Windows."""
    w = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return w if WINDOWS and os.path.exists(w) else sys.executable


def app_autostart_file(home=None, plat=None):
    home, plat = home or os.path.expanduser("~"), plat or app_plat()
    if plat == "win":
        return os.path.join(os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming"), "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "piquet-app.vbs")
    if plat == "mac":
        return os.path.join(home, "Library", "LaunchAgents", "com.piquet.app.plist")
    return os.path.join(home, ".config", "autostart", "piquet-app.desktop")


def app_autostart_text(plat):
    """What starts the app in the tray at sign-in: a Startup-folder script on Windows (it runs pythonw with no window),
    a LaunchAgent on macOS, an autostart entry on Linux."""
    py = app_pythonw() if plat == "win" else sys.executable
    if plat == "win":
        q = lambda v: '""' + v.replace('"', '') + '""'
        return f'CreateObject("WScript.Shell").Run "{q(py)} {q(ENTRY)} app --tray", 0, False\r\n'
    if plat == "mac":
        args = "".join(f"<string>{html.escape(a)}</string>" for a in (py, ENTRY, "app", "--tray"))
        return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                f'<plist version="1.0"><dict><key>Label</key><string>com.piquet.app</string><key>ProgramArguments</key><array>{args}</array>'
                f'<key>WorkingDirectory</key><string>{html.escape(ROOT)}</string><key>RunAtLoad</key><true/></dict></plist>\n')
    return (f'[Desktop Entry]\nType=Application\nName=Piquet\nComment=Piquet in the tray\nExec="{py}" "{ENTRY}" app --tray\n'
            f"Icon={APP_ICON}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n")


def app_autostart(on=None, home=None, plat=None):
    """Open at sign-in: the app started in the tray, its window closed. on=None only reads it. Returns whether it is on."""
    plat = plat or app_plat()
    f = app_autostart_file(home, plat)
    if on is None:
        return os.path.exists(f)
    if on:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(app_autostart_text(plat))
    else:
        try:
            os.remove(f)
        except OSError:
            pass
    return os.path.exists(f)


def app_status():
    """For System, Controls: whether the window can open here and whether it opens at sign-in."""
    return {**app_ready(), "autostart": app_autostart(), "plat": app_plat(), "cmd": f'"{app_pythonw()}" "{ENTRY}" app'}


def app_open(c, start_local):
    """The address to show for a choice, starting Piquet here when it is local and nothing answers yet."""
    if c.get("mode") == "remote":
        return c["url"]
    if not app_port_open() and not APP_STATE["started"]:
        APP_STATE["started"] = True
        start_local()
        app_port_open(wait=30)
    return app_local_url()


def app_tray(window, local):
    """The tray icon and its menu; None when the tray cannot be shown here."""
    try:
        import pystray
        from PIL import Image
    except Exception:
        return None

    def show(*_):
        window.show()
        try:
            window.restore()
        except Exception:
            pass

    def status(*_):
        # By address: Piquet's pages allow no script run from outside them.
        show()
        c = app_cfg()
        window.load_url((c.get("url") if c.get("mode") == "remote" else app_local_url()) + "/#system")

    def pause(*_):
        from piquet.system import system_stop, system_resume  # imported when called: system loads after this
        system_resume() if standby() else system_stop()

    def where(*_):
        try:
            os.remove(APP_CFG)
        except OSError:
            pass
        show()
        window.load_html(APP_CHOOSER)

    def quit_(icon, *_):
        APP_STATE["quit"] = True
        icon.stop()
        window.destroy()

    items = [pystray.MenuItem("Open Piquet", show, default=True)]
    if local:
        items.append(pystray.MenuItem(lambda _: "Resume pulls" if standby() else "Pause pulls", pause))
    items += [pystray.MenuItem("Status", status), pystray.MenuItem("Where it connects…", where), pystray.Menu.SEPARATOR,
              pystray.MenuItem("Quit Piquet" if local and APP_STATE["started"] else "Quit", quit_)]
    try:
        icon = pystray.Icon("piquet", Image.open(APP_ICON), "Piquet", pystray.Menu(*items))
        icon.run_detached()
    except Exception as e:
        log(f"app: no tray icon here ({e})")
        return None
    return icon


def app_main(start_local, hidden=False):
    """`intel.py app`: Piquet in its own window, the tray icon beside it. start_local starts the server and its
    work in this process (for when nothing runs here yet). hidden starts it in the tray with the window closed, as it
    does at sign-in."""
    c = app_cfg()
    if app_plat() == "linux":
        # WebKitGTK draws a blank window where its GPU compositing fails (virtual machines, some drivers).
        os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
    try:
        import webview
        import logging
        # pywebview adds its own script to every page it shows, which Piquet's pages refuse (they allow no eval); the
        # window needs none of it there, so that refusal is not logged on every page.
        logging.getLogger("pywebview").addFilter(lambda r: "unsafe-eval" not in r.getMessage() and "unsafe-eval" not in str(r.exc_info and r.exc_info[1]))
    except Exception:
        print(APP_NEEDS)
        url = app_open(c or {"mode": "local"}, start_local)
        webbrowser.open(url)
        if APP_STATE["started"]:
            while True:
                time.sleep(3600)
        return
    api = AppApi(start_local)
    url = app_open(c, start_local) if c else None
    window = webview.create_window("Piquet", url=url, html=None if url else APP_CHOOSER, js_api=api, width=1440, height=900, min_size=(720, 520),
                                   text_select=True, hidden=bool(hidden and c and app_tray_ok()))
    APP_STATE["window"] = window

    def closing():
        # With a tray icon, closing the window hides it and Piquet keeps running; without one, it quits.
        if APP_STATE["icon"] and not APP_STATE["quit"] and app_cfg().get("close") != "quit":
            window.hide()
            return False
        return True

    def ready():
        APP_STATE["icon"] = app_tray(window, (app_cfg() or {"mode": "local"})["mode"] == "local")

    window.events.closing += closing
    webview.start(ready, private_mode=False, storage_path=os.path.join(DATA, "app-web"))
    if APP_STATE["icon"]:
        try:
            APP_STATE["icon"].stop()
        except Exception:
            pass
    sys.exit(0)


# ================================================================ the installer's choices
# tools/installer.py (the double-click installer) asks for shortcuts, startup, what closing the window does and what
# Piquet is for, then hands them here: `intel.py install-choices` with JSON on stdin. Run again it changes them, so a
# shortcut unticked is taken away. `intel.py install-choices --show` prints what is set now, for the installer's ticks.
INSTALL_USES = ("news", "all", "focus", "custom")
INSTALL_FOCUS = ("war", "politics", "osint", "faith", "local")
INSTALL_STARTUP = ("none", "app", "service")


def _desktop_dir(home, plat):
    """The desktop folder: OneDrive's on a Windows that keeps it there, the one xdg-user-dirs names on Linux."""
    if plat == "win" and os.path.isdir(os.path.join(home, "OneDrive", "Desktop")) and not os.path.isdir(os.path.join(home, "Desktop")):
        return os.path.join(home, "OneDrive", "Desktop")
    if plat == "linux":
        try:
            with open(os.path.join(home, ".config", "user-dirs.dirs"), encoding="utf-8") as f:
                m = re.search(r'^XDG_DESKTOP_DIR="([^"]+)"', f.read(), re.M)
            if m:
                return m.group(1).replace("$HOME", home)
        except OSError:
            pass
    return os.path.join(home, "Desktop")


def shortcut_paths(home=None, plat=None):
    """{"desktop": path, "menu": path}: where the Piquet shortcut goes on the desktop and in the Start menu, the
    Applications folder or the app menu."""
    home, plat = home or os.path.expanduser("~"), plat or app_plat()
    if plat == "win":
        roam = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        return {"desktop": os.path.join(_desktop_dir(home, plat), "Piquet.lnk"),
                "menu": os.path.join(roam, "Microsoft", "Windows", "Start Menu", "Programs", "Piquet.lnk")}
    if plat == "mac":
        return {"desktop": os.path.join(home, "Desktop", "Piquet.app"), "menu": os.path.join(home, "Applications", "Piquet.app")}
    return {"desktop": os.path.join(_desktop_dir(home, plat), "piquet.desktop"),
            "menu": os.path.join(home, ".local", "share", "applications", "piquet.desktop")}


def _linux_entry():
    return (f'[Desktop Entry]\nType=Application\nName=Piquet\nComment=Piquet in its own window\nExec="{sys.executable}" "{ENTRY}" app\n'
            f"Icon={APP_ICON}\nTerminal=false\nCategories=Network;News;\n")


def _mac_bundle(app):
    """Piquet.app: a small bundle whose program starts `intel.py app` with this Python, with Piquet's icon where
    macOS's own sips and iconutil can make one."""
    import shutil, subprocess
    mo, res = os.path.join(app, "Contents", "MacOS"), os.path.join(app, "Contents", "Resources")
    os.makedirs(mo, exist_ok=True)
    os.makedirs(res, exist_ok=True)
    run = os.path.join(mo, "Piquet")
    with open(run, "w", encoding="utf-8") as f:
        f.write(f'#!/bin/sh\ncd "{ROOT}"\nexec "{sys.executable}" "{ENTRY}" app\n')
    os.chmod(run, 0o755)
    with open(os.path.join(app, "Contents", "Info.plist"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                '<plist version="1.0"><dict><key>CFBundleName</key><string>Piquet</string><key>CFBundleExecutable</key><string>Piquet</string>'
                '<key>CFBundleIdentifier</key><string>com.piquet.launcher</string><key>CFBundlePackageType</key><string>APPL</string>'
                '<key>CFBundleIconFile</key><string>piquet</string></dict></plist>\n')
    if shutil.which("sips") and shutil.which("iconutil") and not os.path.exists(os.path.join(res, "piquet.icns")):
        st = os.path.join(res, "piquet.iconset")
        os.makedirs(st, exist_ok=True)
        for s in (16, 32, 128, 256):
            for n, px in ((f"icon_{s}x{s}.png", s), (f"icon_{s}x{s}@2x.png", s * 2)):
                subprocess.run(["sips", "-z", str(px), str(px), APP_ICON, "--out", os.path.join(st, n)], capture_output=True, timeout=30)
        subprocess.run(["iconutil", "-c", "icns", st, "-o", os.path.join(res, "piquet.icns")], capture_output=True, timeout=30)
        shutil.rmtree(st, ignore_errors=True)


def _win_link(path):
    """A Windows shortcut (.lnk) that opens Piquet's window with pythonw, made by PowerShell's WScript.Shell."""
    import subprocess
    ico = os.path.join(ROOT, "tools", "windows", "piquet.ico")
    q = lambda v: "'" + str(v).replace("'", "''") + "'"
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({q(path)});$s.TargetPath={q(app_pythonw())};"
          f"$s.Arguments={q(chr(34) + ENTRY + chr(34) + ' app')};$s.WorkingDirectory={q(ROOT)};$s.Description='Piquet in its own window';"
          f"$s.IconLocation={q(ico)};$s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True, timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise OSError((r.stderr or r.stdout or "PowerShell could not make the shortcut").strip()[:200])


def shortcut_set(where, on, home=None, plat=None):
    """Make (on) or take away one Piquet shortcut, "desktop" or "menu". Returns whether it is there now."""
    import shutil, subprocess
    plat = plat or app_plat()
    p = shortcut_paths(home, plat)[where]
    if not on:
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.lexists(p):
            os.remove(p)
        return os.path.lexists(p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if plat == "win":
        _win_link(p)
    elif plat == "mac":
        if where == "desktop":
            app = shortcut_paths(home, plat)["menu"]
            if not os.path.isdir(app):
                _mac_bundle(app)
            if not os.path.lexists(p):
                os.symlink(app, p)
        else:
            _mac_bundle(p)
    else:
        with open(p, "w", encoding="utf-8") as f:
            f.write(_linux_entry())
        os.chmod(p, 0o755)
        if where == "desktop" and shutil.which("gio"):
            subprocess.run(["gio", "set", p, "metadata::trusted", "true"], capture_output=True, timeout=10)
    return os.path.lexists(p)


def install_state(home=None, plat=None):
    """What is set now, for the installer's ticks when it runs again."""
    from piquet.system import service_installed  # imported when called: defined later
    plat = plat or app_plat()
    sp = shortcut_paths(home, plat)
    try:
        svc = bool(service_installed())
    except Exception:
        svc = False
    c = app_cfg()
    return {"desktop": os.path.lexists(sp["desktop"]), "menu": os.path.lexists(sp["menu"]),
            "startup": "service" if svc else "app" if app_autostart(home=home, plat=plat) else "none",
            "close": c.get("close") or "tray", "use": kv_get("install_use"), "plat": plat}


def install_clean(ch):
    """The installer's choices, checked: ValueError for anything it could not have sent."""
    if not isinstance(ch, dict):
        raise ValueError("The choices must be a JSON object.")
    use = ch.get("use") or {}
    pick, focus = use.get("pick"), [x for x in use.get("focus") or [] if x in INSTALL_FOCUS]
    if pick not in INSTALL_USES:
        raise ValueError(f"use.pick must be one of {', '.join(INSTALL_USES)}.")
    if pick == "focus" and not focus:
        raise ValueError("Only what I care about needs at least one focus.")
    if ch.get("startup", "none") not in INSTALL_STARTUP:
        raise ValueError(f"startup must be one of {', '.join(INSTALL_STARTUP)}.")
    return {"desktop": bool(ch.get("desktop")), "menu": bool(ch.get("menu")), "startup": ch.get("startup", "none"),
            "close": "quit" if ch.get("close") == "quit" else "tray", "use": {"pick": pick, "focus": focus if pick == "focus" else []}}


def install_apply(ch, home=None, plat=None):
    """Carry out the installer's choices. Returns (worked, lines said)."""
    from piquet.system import install_service, service_installed, uninstall_service  # imported when called: defined later
    ch, plat, lines, ok = install_clean(ch), plat or app_plat(), [], True
    where = {"win": "the Start menu", "mac": "Applications"}.get(plat, "the app menu")
    for k, name in (("desktop", "the desktop"), ("menu", where)):
        try:
            had = os.path.lexists(shortcut_paths(home, plat)[k])
            now = shortcut_set(k, ch[k], home, plat)
            if now != had:
                lines.append(f"Piquet {'added to' if now else 'taken off'} {name}.")
        except (OSError, ValueError) as e:
            ok = False
            lines.append(f"The shortcut on {name} could not be made: {e}")
    kv_set("desktop_launchers", time.time())        # Piquet's first run leaves the shortcuts as chosen here
    # Where the app connects is this computer, and what closing it does, so its own first run asks nothing.
    app_cfg_save("local")
    app_set_close(ch["close"])
    lines.append("Closing Piquet's window " + ("quits it." if ch["close"] == "quit" else "keeps it running in the tray."))
    st = ch["startup"]
    if st != "service" and service_installed():
        _, said = uninstall_service()
        lines += said
    app_autostart(st == "app", home=home, plat=plat)
    if st == "app":
        lines.append("Piquet opens in the tray when you sign in.")
    elif st == "service":
        good, said = install_service()
        ok = ok and good
        lines += said
    else:
        lines.append("Piquet starts only when you open it.")
    kv_set("install_use", ch["use"])
    return ok, lines


# What this file adds, for `from piquet.desktop import *`: every name defined here.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
