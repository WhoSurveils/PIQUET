"""Running the program: updates, the Log and Network pages, the service on each system, restart, stop and the
clean sweep, and the code map.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import base64, gzip, hashlib, html, json, os, re, secrets, shutil, signal, socket, subprocess, sys, threading, time, zlib, queue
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

_SHARED = set(globals())


# ================================================================ updates
# The daily check for a new version, signed updates and the Update button. Only the Update button installs.
UPDATING = threading.Lock()


UPDATE_TIMER = "/etc/systemd/system/watch-update.timer"
UPDATE_EVERY = 86400  # the daily check for a new version


def update_check_on():
    """The daily check for a new version (Settings, Updates). It only says one is out; the
    Update button installs it. On unless the reader turned it off."""
    v = kv_get("update_check")
    return bool(CFG.get("update_check", True) if v is None else v)


def auto_update_on():
    """Whether new versions install by themselves (the Pi's watch-update.timer runs), the reader's choice in Settings,
    Updates. On unless turned off."""
    v = kv_get("auto_update")
    return bool(CFG.get("auto_update", True) if v is None else v)


def apply_update_timer():
    """The Pi image ships a timer that installs new versions on its own: on or off as Settings, Updates says. Uses the
    passwordless sudo the Update button already uses. Returns an error to show, or None."""
    want = "on" if auto_update_on() else "off"
    if not os.path.exists(UPDATE_TIMER) or kv_get("update_timer_applied") == want:
        return None
    cmd = ["enable", "--now"] if want == "on" else ["disable", "--now"]
    try:
        r = subprocess.run(["sudo", "-n", "systemctl", *cmd, "watch-update.timer"], capture_output=True, text=True, timeout=30)
        if r.returncode:
            return f"Could not turn the Pi's update timer {want}: {(r.stderr.strip() or 'sudo refused')[:160]}"
    except (OSError, subprocess.SubprocessError) as e:
        return f"Could not turn the Pi's update timer {want}: {e}"
    kv_set("update_timer_applied", want)
    log(f"update timer: {want}, " + ("new versions install by themselves" if want == "on" else "new versions install only with the Update button"))
    return None


stop_update_timer = apply_update_timer   # its old name


JOURNAL_CAP = "/etc/systemd/journald.conf.d/piquet.conf"


def apply_journal_cap():
    """On the Pi, cap the system journal at 200 MB once, so console lines never fill the disk.
    Uses the passwordless sudo the Update button already uses. Elsewhere it does nothing."""
    if not os.path.exists(UPDATE_TIMER) or os.path.exists(JOURNAL_CAP):
        return
    conf = "# Set by Piquet.\n[Journal]\nSystemMaxUse=200M\nSystemMaxFileSize=20M\nMaxRetentionSec=2week\n"
    try:
        for cmd, data in ((["mkdir", "-p", os.path.dirname(JOURNAL_CAP)], None), (["tee", JOURNAL_CAP], conf),
                          (["systemctl", "restart", "systemd-journald"], None)):
            if subprocess.run(["sudo", "-n", *cmd], input=data or "", capture_output=True, text=True, timeout=30).returncode:
                return
        log("journal: capped at 200 MB")
    except (OSError, subprocess.SubprocessError):
        pass


UPDATE_SCRIPT = "/usr/local/sbin/watch-update.sh"


def apply_update_script():
    """On the Pi, keep the updater the repo ships (deploy/watch-update.sh) installed. It loads new
    code before switching to it and rolls back when Piquet does not come up. The new file goes in
    under another name and is renamed over the old, since the updater may be running right now
    (it restarts Piquet) and bash reads a script as it goes."""
    src = os.path.join(ROOT, "deploy", "watch-update.sh")
    if not os.path.exists(UPDATE_TIMER) or not os.path.exists(src):
        return
    try:
        with open(src, encoding="utf-8") as f:
            want = f.read()
        try:
            with open(UPDATE_SCRIPT, encoding="utf-8") as f:
                if f.read() == want:
                    return
        except OSError:
            pass
        for cmd in (["install", "-m", "755", src, UPDATE_SCRIPT + ".new"], ["mv", "-f", UPDATE_SCRIPT + ".new", UPDATE_SCRIPT]):
            r = subprocess.run(["sudo", "-n", *cmd], capture_output=True, text=True, timeout=30)
            if r.returncode:
                log(f"update: could not install the newer updater: {(r.stderr or '').strip()[:160]}")
                return
        log("update: installed the newer updater (checks new code loads, rolls back if Piquet does not start)")
    except (OSError, subprocess.SubprocessError) as e:
        log(f"update: could not install the newer updater: {e}")


# ---------------------------------------------------------------- signed updates
# deploy/trusted-signers lists who may publish updates for this copy, in git's allowed-signers format:
# one line each, a name and an SSH public key. With no keys in it, updates are not verified and the
# System page says so. The list is always read from the version already running, never from the
# download, so an update cannot add its own signer. A new list arrives in an update signed by
# someone on the old one. The Pi's updater (deploy/watch-update.sh) does the same check.
TRUST_FILE = "deploy/trusted-signers"
UPDATE_CHECK = "update-check"  # data/update-check: the last verdict, written by either updater


def trusted_signers(rev="HEAD"):
    """[(name, fingerprint, line)] for each key the running version trusts to publish updates."""
    r = git("show", f"{rev}:{TRUST_FILE}", timeout=10)
    out = []
    for line in (r.stdout if r.returncode == 0 else "").splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#"):
            continue
        k = next((i for i, x in enumerate(parts) if x.startswith(("ssh-", "ecdsa-", "sk-"))), None)
        if k is None or k + 1 >= len(parts):
            continue
        try:
            blob = base64.b64decode(parts[k + 1], validate=True)
        except ValueError:
            continue
        out.append((parts[0], "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("="), line.strip()))
    return out


def note_update_check(state, sha, why):
    """Keep the last verdict where the System page reads it: verified, unverified or held."""
    try:
        with open(os.path.join(DATA, UPDATE_CHECK), "w", encoding="utf-8") as f:
            json.dump({"state": state, "commit": sha[:7], "why": why, "at": time.time()}, f)
    except OSError as e:
        log(f"update: could not note the check: {e}")


# Where updates come from (Settings, Updates): the install's own origin, or a fork of the reader's, kept as the git
# remote "fork". The Pi's updater reads data/update-source ("remote branch") so both install from the same place.
UPDATE_SOURCE_FILE = "update-source"
FORK_REMOTE = "fork"
FORK_URL_RE = re.compile(r"(https://[\w.-]+(?::\d+)?/[\w.~/-]+|git@[\w.-]+:[\w.~/-]+)")
BRANCH_RE = re.compile(r"[A-Za-z0-9][\w./-]{0,99}")


def update_source():
    """{from: origin or fork, url, branch} as Settings, Updates has it."""
    v = kv_get("update_source") or {}
    fork = v.get("from") == "fork" and bool(v.get("url"))
    return {"from": "fork" if fork else "origin", "url": v.get("url") or "", "branch": (v.get("branch") or "main") if fork else "main"}


def update_ref():
    """(remote, branch) updates come from."""
    s = update_source()
    return (FORK_REMOTE, s["branch"]) if s["from"] == "fork" else ("origin", "main")


def _masked_remote(name):
    r = git("remote", "get-url", name, timeout=10)
    return re.sub(r"//[^@/]*@", "//", r.stdout.strip()) if r.returncode == 0 else ""


def update_ahead():
    """Commits this copy has that the chosen source does not (as last fetched): a fork's own, or one made here."""
    remote, branch = update_ref()
    r = git("rev-list", "--count", f"{remote}/{branch}..HEAD", timeout=10)
    return int(r.stdout.strip() or 0) if r.returncode == 0 else 0


def update_source_view():
    s = update_source()
    return {**s, "origin": _masked_remote("origin"), "fork_url": _masked_remote(FORK_REMOTE) or s["url"], "ahead": update_ahead()}


def update_source_set(b):
    """Pick where updates come from. A fork needs an https or git@ address with no name or token in it, and a branch."""
    frm = b.get("from")
    if frm not in ("origin", "fork"):
        raise ValueError("Pick origin or your fork.")
    cur = kv_get("update_source") or {}
    url = str(b.get("url", cur.get("url")) or "").strip().rstrip("/")
    branch = str(b.get("branch") or cur.get("branch") or "main").strip()
    if frm == "fork":
        if re.match(r"https://[^/]*@", url):
            raise ValueError("Leave the name or token out of the address: a public fork needs none.")
        if not FORK_URL_RE.fullmatch(url):
            raise ValueError("Give the fork's address, like https://github.com/you/piquet.git")
        if not BRANCH_RE.fullmatch(branch) or ".." in branch:
            raise ValueError("That isn't a branch name.")
        if not os.path.isdir(os.path.join(ROOT, ".git")):
            raise ValueError("This copy of Piquet wasn't installed with git, so it can't update itself.")
        has = git("remote", "get-url", FORK_REMOTE, timeout=10).returncode == 0
        r = git("remote", "set-url" if has else "add", FORK_REMOTE, url, timeout=10)
        if r.returncode:
            raise ValueError((r.stderr.strip().splitlines() or ["git refused the address"])[-1])
    kv_set("update_source", {"from": frm, "url": url, "branch": branch})
    remote, br = update_ref()
    try:
        with open(os.path.join(DATA, UPDATE_SOURCE_FILE), "w", encoding="utf-8") as f:
            f.write(f"{remote} {br}\n")
    except OSError as e:
        log(f"update: could not note the source: {e}")
    kv_set("update_available", None)
    record("system", "update", "ok", f"Updates now come from {'your fork, ' + _masked_remote(FORK_REMOTE) + ' ' + br if frm == 'fork' else 'origin'}")
    return update_source_view()


def update_target():
    """(commit, what) an update moves to: the newest change on the source's branch (origin's main, or the fork's).
    Fetches first."""
    t0 = time.time()
    rname, branch = update_ref()
    r = git("fetch", "-q", rname, branch, timeout=90)
    remote = git("remote", "get-url", rname, timeout=10).stdout.strip()
    # git's own traffic, outside Piquet's opener, still goes in the network log.
    net_note({"method": "GIT", "url": masked_url(remote) if remote.startswith("http") else remote, "site": host_of(remote) or remote.split("@")[-1].split(":")[0],
              "ok": not r.returncode, "status": None, "err": (r.stderr.strip().splitlines() or [""])[-1][:200] if r.returncode else "",
              "fields": "", "t": t0}, "updates")
    if r.returncode:
        raise RuntimeError((r.stderr.strip().splitlines() or ["unknown error"])[-1])
    return git("rev-parse", f"{rname}/{branch}", timeout=10).stdout.strip(), f"the newest change on {'your fork' if rname == FORK_REMOTE else 'main'}"


def update_diverged(new):
    """This copy has commits the update does not: installing would drop them, so it waits for a merge by hand."""
    return git("merge-base", "--is-ancestor", "HEAD", new, timeout=10).returncode != 0


DIVERGED_SAY = ("This copy has commits the update source doesn't have (from your fork, or made here). Piquet won't drop them: "
                "merge them by hand (git fetch, then git merge), then press Update.")


def update_available():
    """What the last check found, while this copy is still behind it: commit, date, changes and their titles."""
    v = kv_get("update_available")
    return v if isinstance(v, dict) and v.get("commit") else None


def check_for_update(force=False):
    """Ask GitHub whether a newer Piquet is out and say so: on the Update button, the Log and to
    dossiers that carry update notices, once per version. Never installs anything; the Update
    button does. Runs once a day while the check is on, and whenever Check for updates is pressed.
    Returns what is available, or None."""
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        return None
    if not force and (not update_check_on() or over_budget()):
        return update_available()
    if not UPDATING.acquire(blocking=False):
        return update_available()
    try:
        kv_set("update_checked", time.time())
        new, _ = update_target()
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        record("update", "check", "fail", f"Couldn't check GitHub for a new version: {e}")
        if force:
            raise RuntimeError(f"Couldn't check GitHub: {e}")
        return update_available()
    finally:
        UPDATING.release()
    if git("merge-base", "--is-ancestor", new, "HEAD", timeout=10).returncode == 0:
        kv_set("update_available", None)
        return None
    titles = git("log", "--no-merges", "--format=%s", f"HEAD..{new}", timeout=10).stdout.splitlines()
    info = {"commit": new[:7], "date": git("log", "-1", "--format=%cs", new, timeout=10).stdout.strip(),
            "changes": len(titles) or 1, "titles": titles[:15], "at": time.time(), "source": update_source()["from"],
            "diverged": update_diverged(new)}
    prev = update_available() or {}
    kv_set("update_available", info)
    if prev.get("commit") != info["commit"]:
        n = info["changes"]
        record("update", "available", "ok", f"A new version is out: {info['commit']} ({info['date']}), {n} change{'s' * (n != 1)}. "
               "Press Update to install it.", "\n".join(titles))
        try:
            send_push(f"{APP} {info['commit']} is out", "\n".join(f"- {t}" for t in titles[:15])
                      + "\n\nPress Update in Piquet to install it.", lan_url(), "low", what="update")
        except Exception as e:
            log(f"update notice not sent: {e}")
    return info


def daily_update():
    """The daily check, and where no update timer of its own installs new versions (Windows, macOS, Linux other
    than the Pi image), the install too when Settings, Updates has "Install new versions by themselves" on. It waits
    up to two hours for a pull to finish, as the Pi's timer does, and skips a copy with local edits (Update says why)."""
    info = check_for_update()
    if not info or not auto_update_on() or os.path.exists(UPDATE_TIMER) or info.get("diverged"):
        return
    end = time.time() + 7200
    while WORK.locked() and time.time() < end:
        time.sleep(60)
    if WORK.locked():
        record("update", "auto", "warn", f"{info['commit']} not installed by itself: a pull ran for two hours. Press Update, or it tries again tomorrow.")
        return
    record("update", "auto", "ok", f"Installing {info['commit']} by itself (Settings, Updates)")
    self_update()


def update_check_due():
    """The daily check, a few minutes after start so it never competes with starting up."""
    return (update_check_on() and os.path.isdir(os.path.join(ROOT, ".git")) and time.time() - STARTED > 300
            and time.time() - (kv_get("update_checked") or 0) >= UPDATE_EVERY)


def verify_update(sha):
    """(ok, why) for the commit an update would move to: signed by a trusted key, or no trusted keys
    at all (ok, not verified). Anything else holds the update."""
    signers = trusted_signers()
    if not CFG.get("verify_updates", True):
        why = "Not verified: signature checks are off (Settings, Updates)."
        note_update_check("unverified", sha, why)
        return True, why
    if not signers:
        why = f"Not verified: {TRUST_FILE} lists no trusted signers."
        note_update_check("unverified", sha, why)
        return True, why
    path = os.path.join(DATA, "trusted-signers.check")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(x[2] for x in signers) + "\n")
    try:
        r = git("-c", "gpg.format=ssh", "-c", f"gpg.ssh.allowedSignersFile={path}",
                "verify-commit", sha, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        r = subprocess.CompletedProcess([], 1, "", str(e))
    out = (r.stderr + r.stdout).strip()
    if r.returncode == 0:
        why = next((x for x in out.splitlines() if x.startswith("Good")), "Signed by a trusted key.")
        note_update_check("verified", sha, why)
        return True, why
    why = (f"Update {sha[:7]} held: it is not signed by a key in {TRUST_FILE}"
           + (f" ({out.splitlines()[-1][:160]})" if out else "") + ".")
    note_update_check("held", sha, why)
    return False, why


def update_view():
    """Where updates come from, who is trusted to sign them, and the last verdict, for the System page."""
    r = git("remote", "get-url", "origin", timeout=10)
    remote = re.sub(r"//[^@/]*@", "//", r.stdout.strip()) if r.returncode == 0 else ""
    try:
        last = json.load(open(os.path.join(DATA, UPDATE_CHECK), encoding="utf-8"))
    except (OSError, ValueError):
        last = None
    signers = trusted_signers()
    src = update_source_view()
    if src["from"] == "fork":
        remote = src["fork_url"]
    return {"remote": remote, "branch": src["branch"], "source": src, "verify": bool(signers), "last": last,
            "signers": [{"name": n, "fp": fp} for n, fp, _ in signers]}


def self_update():
    """The Update button, noted on the Log page with how it went."""
    code, body = _self_update()
    say = {"current": "Already up to date", "updating": f"Updating to {body.get('to')}; Piquet restarts on the new code",
           "downloaded": f"Downloaded {body.get('to')}; restart Piquet to run it"}
    record("update", "button", "ok" if code == 200 else "fail", body.get("error") or say.get(body.get("status"), str(body)))
    return code, body


def _self_update():
    """Update button: fetch the newest Piquet from GitHub and switch to it.
    On the Pi this starts watch-update.service. Elsewhere it fast-forwards the checkout,
    refusing when there are local edits, and restarts only when systemd will bring it back."""
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        return 400, {"error": "This copy of Piquet wasn't installed with git, so it can't update itself."}
    if not UPDATING.acquire(blocking=False):
        return 409, {"error": "An update is already running."}
    try:
        try:
            new, what = update_target()
        except RuntimeError as e:
            return 502, {"error": f"Couldn't check GitHub: {e}"}
        head = git("rev-parse", "HEAD").stdout.strip()
        if head == new:
            kv_set("update_available", None)
            return 200, {"status": "current", "version": VERSION}
        if git("merge-base", "--is-ancestor", new, "HEAD").returncode == 0:
            kv_set("update_available", None)
            return 200, {"status": "current", "version": VERSION, "note": f"This copy is already newer than {what}."}
        if update_diverged(new):
            note_update_check("held", new, DIVERGED_SAY)
            return 409, {"error": DIVERGED_SAY}
        ok, why = verify_update(new)
        if not ok:
            record("update", "held", "warn", why)
            return 409, {"error": why}
        try:
            # Pressed by hand: install now, even while a pull is running (the timer's update waits for it).
            try:
                with open(os.path.join(DATA, "update-now"), "w") as f:
                    f.write(str(int(time.time())))
            except OSError:
                pass
            r = subprocess.run(["sudo", "-n", "systemctl", "start", "--no-block", "watch-update.service"],
                               capture_output=True, text=True, timeout=20)
            if r.returncode == 0:
                log(f"update: started watch-update.service for {new[:7]}")
                kv_set("update_available", None)
                return 200, {"status": "updating", "to": new[:7]}
        except (OSError, subprocess.SubprocessError):
            pass
        if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
            return 409, {"error": "This copy has local edits, so Update won't overwrite them. Update it by hand."}
        r = git("merge", "-q", "--ff-only", new)
        if r.returncode:
            return 409, {"error": "This copy has its own commits, so Update can't move it. Update it by hand."}
        ok, why = code_loads()
        if not ok:
            # The new code would not start: go back to what ran, as the Pi's updater does.
            git("reset", "-q", "--keep", head)
            return 409, {"error": f"The new version would not start here, so this copy stays on {head[:7]}. {why}"}
        log(f"update: moved to {new[:7]}")
        kv_set("update_available", None)
        # On the new code: systemd or launchd brings it back, and anything else starts a fresh copy of itself.
        restart_self(2)
        return 200, {"status": "updating", "to": new[:7]}
    except subprocess.TimeoutExpired:
        return 504, {"error": "GitHub took too long to answer. Try again in a minute."}
    finally:
        UPDATING.release()


# ================================================================ activity log: the Log page's summary
# Built from the activity log in piquet/core.py: what the Log page opens with.
def log_summary(hours=24):
    """What the Log page opens with: totals by kind and outcome, each pull's last success and last
    failure, the briefs and pushes, the phone requests, and the failures grouped by message."""
    from piquet.scheduler import TASKS, pull_label  # imported when called: defined later
    flush_events()
    since = time.time() - hours * 3600
    c = db()
    rows = c.execute("SELECT id, ts, kind, name, status, summary, n, secs, bytes FROM events WHERE ts>=? ORDER BY id",
                     (since,)).fetchall()
    counts = defaultdict(Counter)
    errs, pulls = {}, {}
    names = defaultdict(set)
    for i, ts, kind, name, status, summary, n, secs, nb in rows:
        names[kind].add(name)
        counts[kind][status] += n
        if kind == "pull":
            p = pulls.setdefault(name, {"name": name, "label": pull_label(name), "runs": 0, "fails": 0, "secs": 0.0,
                                        "bytes": 0, "last_ok": None, "last_fail": None, "error": ""})
            if status in ("ok", "fail"):
                p["runs"] += n
                p["secs"] += secs or 0
                p["bytes"] += nb or 0
            if status == "ok":
                p["last_ok"] = ts
            elif status == "fail":
                p["fails"] += n
                p["last_fail"], p["error"] = ts, summary
        if status == "fail" and kind != "console":
            k = error_key(summary)
            e = errs.setdefault(k, {"key": k, "kind": kind, "name": name, "count": 0, "first": ts, "last": ts, "example": summary})
            e["count"] += n
            e["last"], e["example"] = ts, summary
    # Every news pull that is on gets a row, even one that has not run in the window.
    for name, every, _ in TASKS:
        if every() and name not in pulls:
            pulls[name] = {"name": name, "label": pull_label(name), "runs": 0, "fails": 0, "secs": 0, "bytes": 0,
                           "last_ok": kv_get("ok:" + name), "last_fail": (kv_get("fail:" + name) or {}).get("at"),
                           "error": (kv_get("fail:" + name) or {}).get("error", "")}
    for p in pulls.values():
        p["avg_secs"] = round(p["secs"] / p["runs"], 1) if p["runs"] else None
        p["mb"] = round(p["bytes"] / 1e6, 1)
        p["news"] = p["name"] in NEWS_PULLS
        p["failing"] = bool(p["last_fail"] and (not p["last_ok"] or p["last_fail"] > p["last_ok"]))
    last = lambda kind, name=None: next(({"ts": r[1], "status": r[4], "summary": r[5]} for r in reversed(rows)
                                         if r[2] == kind and (name is None or r[3] == name)), None)
    bt = brief_times()
    ids = {k: brief_id(k, brief_slot(bt[k])) if k in bt else datetime.now(TZ).strftime("%Y-%m-%d-") + k for k in BRIEF_NAMES}
    # "sent:" marks a brief as handled, sent or not; brief_delivery says who actually got it.
    handled = {k: kv_get("sent:" + ids[k]) for k in BRIEF_NAMES}
    got = kv_get("brief_delivery", {}) or {}
    return {"hours": hours, "now": time.time(),
            "counts": {k: dict(v) for k, v in counts.items()},
            "failures": sum(v.get("fail", 0) for k, v in counts.items() if k != "console"),
            "warnings": sum(v.get("warn", 0) for k, v in counts.items() if k != "console"),
            "console_fails": counts["console"].get("fail", 0),
            "pulls": sorted(pulls.values(), key=lambda p: (not p["failing"], not p["news"], p["label"])),
            "errors": sorted(errs.values(), key=lambda e: -e["last"])[:25],
            "briefs": {k: {"name": BRIEF_NAMES[k], "time": brief_times().get(k), "handled": handled[k],
                           "sent": (got.get(ids[k]) or {}).get("at") if (got.get(ids[k]) or {}).get("to") else None,
                           "delivery": got.get(ids[k]), "outcome": delivery_text(BRIEF_NAMES[k], got[ids[k]]) if ids[k] in got else "",
                           "last": last("brief", k)}
                       for k in BRIEF_NAMES},
            "last_request": last("request", "phone"), "last_push": last("push"),
            "state": {"busy": STATE["busy"], "over_budget": over_budget(), "version": VERSION.get("commit"),
                      "started": next((r[1] for r in reversed(rows) if r[2] == "system" and r[3] == "start"), None),
                      "month_gb": round(month_used() / 1e9, 2), "disk_mb": disk_mb()},
            "kinds": EV_KINDS, "names": {k: sorted(v) for k, v in names.items()}}


# ================================================================ network log: the Network page
# Built from the network log in piquet/core.py: the Network page's rows and totals.
def net_view(feat="", site="", show="", q="", before=None):
    """The Network page: the rows asked for, and the week by feature and as uploads."""
    from piquet.scheduler import TASKS, pull_label  # imported when called: defined later
    rows, more = net_query(feat, site, show, q, before)
    since = time.time() - NET_KEEP_DAYS * 86400
    by = db().execute("SELECT feat, COUNT(*), SUM(down), SUM(up), SUM(fields != ''), SUM(ok = 0) FROM netlog WHERE t >= ? GROUP BY feat ORDER BY COUNT(*) DESC",
                      (since,)).fetchall()
    ups = db().execute("SELECT site, method, fields, COUNT(*), MAX(t), SUM(up) FROM netlog WHERE t >= ? AND fields != '' GROUP BY site, method, fields "
                       "ORDER BY MAX(t) DESC LIMIT 60", (since,)).fetchall()
    names = {k: v[0] for k, v in usage_about().items()}
    return {"rows": rows, "more": more, "days": NET_KEEP_DAYS,
            "feats": [{"feat": f, "label": names.get(f, pull_label(f) if f in {n for n, _, _ in TASKS} else f.title()), "n": n, "down": d or 0, "up": u or 0,
                       "uploads": up or 0, "fails": fl or 0} for f, n, d, u, up, fl in by],
            "uploads": [{"site": s_, "method": m, "fields": fi, "n": n, "last": t, "up": u or 0} for s_, m, fi, n, t, u in ups]}


# ================================================================ running as a service, on each system
# python3 intel.py install-service: a systemd user unit on Linux, a launch agent on a Mac, a task at sign-in on
# Windows. None needs administrator rights. uninstall-service takes it away again.
WIN_TASK = "Piquet"
MAC_AGENT = "com.piquet.watch"
SYS_UNIT = "/etc/systemd/system/watch.service"   # the Pi's, installed by hand or by pi-setup
LOG_KEEP, LOG_MB = 3, 5                            # service log files kept, and each one's size


def service_paths():
    """Where this system's service definition and its log go."""
    home = os.path.expanduser("~")
    if WINDOWS:
        return {"kind": "task", "file": os.path.join(DATA, "piquet-task.xml"), "log": os.path.join(DATA, "logs")}
    if MAC:
        return {"kind": "launchd", "file": os.path.join(home, "Library", "LaunchAgents", MAC_AGENT + ".plist"),
                "log": os.path.join(home, "Library", "Logs", APP)}
    return {"kind": "systemd", "file": os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "systemd", "user", "watch.service"),
            "log": ""}


def service_python():
    """The Python that runs the service: on Windows the one with no console window, when it is there."""
    exe = sys.executable
    if WINDOWS:
        quiet = os.path.join(os.path.dirname(exe), "pythonw.exe")
        return quiet if os.path.exists(quiet) else exe
    return exe


def service_unit():
    """The systemd user unit: like watch.service, for this user and this folder."""
    q = lambda p: '"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return ("[Unit]\nDescription=Piquet (installed as watch): local intel picture\nAfter=network-online.target\nWants=network-online.target\n\n"
            f"[Service]\nType=simple\nWorkingDirectory={ROOT}\nExecStart={q(service_python())} {q(ENTRY)} run\n"
            "Restart=on-failure\nRestartSec=15\nEnvironment=PYTHONUNBUFFERED=1\nNice=5\nUMask=0077\nKillMode=mixed\nTimeoutStopSec=30\n\n"
            "[Install]\nWantedBy=default.target\n")


def service_plist():
    """The launch agent: starts Piquet at log in and again whenever it stops."""
    x = lambda s: html.escape(str(s), quote=False)
    args = "".join(f"<string>{x(a)}</string>" for a in (service_python(), ENTRY, "run", "--service"))
    log = os.path.join(service_paths()["log"], "launchd.log")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            f'<plist version="1.0"><dict><key>Label</key><string>{MAC_AGENT}</string><key>ProgramArguments</key><array>{args}</array>'
            f'<key>WorkingDirectory</key><string>{x(ROOT)}</string><key>RunAtLoad</key><true/><key>KeepAlive</key><true/>'
            '<key>ThrottleInterval</key><integer>15</integer>'
            '<key>EnvironmentVariables</key><dict><key>PIQUET_SERVICE</key><string>launchd</string><key>PYTHONUNBUFFERED</key><string>1</string></dict>'
            f'<key>StandardErrorPath</key><string>{x(log)}</string><key>StandardOutPath</key><string>{x(log)}</string></dict></plist>\n')


def service_task_xml():
    """The Windows task: at this user's sign-in, with no time limit, on battery too, started again if it fails.
    schtasks /SC ONLOGON alone would stop it after three days and never start it on battery."""
    x = lambda s: html.escape(str(s), quote=False)
    user = "\\".join(p for p in (os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")) if p)
    return ('<?xml version="1.0" encoding="UTF-16"?>\n<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
            f'<RegistrationInfo><Description>{APP}: local intel picture</Description></RegistrationInfo>'
            f'<Triggers><LogonTrigger><Enabled>true</Enabled>{f"<UserId>{x(user)}</UserId>" if user else ""}</LogonTrigger></Triggers>'
            f'<Principals><Principal id="Author">{f"<UserId>{x(user)}</UserId>" if user else ""}<LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>'
            '<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>'
            '<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><ExecutionTimeLimit>PT0S</ExecutionTimeLimit><StartWhenAvailable>true</StartWhenAvailable>'
            '<RestartOnFailure><Interval>PT1M</Interval><Count>999</Count></RestartOnFailure><Enabled>true</Enabled></Settings>'
            f'<Actions Context="Author"><Exec><Command>{x(service_python())}</Command><Arguments>"{x(ENTRY)}" run --service</Arguments>'
            f'<WorkingDirectory>{x(ROOT)}</WorkingDirectory></Exec></Actions></Task>\n')


def _svc_run(cmd):
    """(worked, what it said) for one step of an install."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return r.returncode == 0, (r.stderr or r.stdout or "").strip()[:300]
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)[:300]


def service_keep_prev():
    """Before a new service definition is written: a copy of the one there now, so it can be put back if the new
    one does not start. The path of the copy, or None when there was none."""
    P = service_paths()
    if P["kind"] == "task" or not os.path.exists(P["file"]):
        return None
    prev = P["file"] + ".prev"
    shutil.copy2(P["file"], prev)
    return prev


def service_reload_steps():
    """What makes the service manager read the definition again after it was put back."""
    P = service_paths()
    if P["kind"] == "systemd":
        return [["systemctl", "--user", "daemon-reload"]]
    return []


def service_put_back(prev):
    """The new definition did not start: put the previous one back and start it. (worked, what it said)."""
    P = service_paths()
    if not prev or not os.path.exists(prev):
        return False, "no previous definition to put back"
    os.replace(prev, P["file"])
    for cmd in service_reload_steps():
        _svc_run(cmd)
    return service_start()


def service_register():
    """Writes this system's service and registers it to start at sign-in or boot, without starting it now.
    (worked, lines to print)."""
    P, out = service_paths(), []
    if P["kind"] == "systemd" and os.path.exists(SYS_UNIT):
        return False, [f"{SYS_UNIT} is already installed for the whole machine, so nothing was added.",
                       "Restart it with: sudo systemctl restart watch"]
    if P["kind"] == "systemd" and not shutil.which("systemctl"):
        return False, ["This system has no systemd. Start Piquet from your system's own startup list with:",
                       f'  "{service_python()}" "{ENTRY}" run']
    os.makedirs(os.path.dirname(P["file"]), exist_ok=True)
    if P["log"]:
        os.makedirs(P["log"], exist_ok=True)
    if P["kind"] == "task":
        with open(P["file"], "w", encoding="utf-16") as f:
            f.write(service_task_xml())
        ok, said = _svc_run(["schtasks", "/Create", "/TN", WIN_TASK, "/XML", P["file"], "/F"])
        if not ok:
            return False, [f"Windows refused the task: {said}", f'Try in this window: schtasks /Create /TN {WIN_TASK} /XML "{P["file"]}" /F']
        return True, [f"Added the task {WIN_TASK}: Piquet starts when you sign in, with no window, on battery too.",
                      f"Its log: {os.path.join(P['log'], 'piquet.log')}"]
    if P["kind"] == "launchd":
        with open(P["file"], "w", encoding="utf-8") as f:
            f.write(service_plist())
        return True, [f"Added the launch agent {MAC_AGENT}: Piquet starts when you log in and comes back if it stops.",
                      f"Its log: {os.path.join(P['log'], 'piquet.log')}"]
    with open(P["file"], "w", encoding="utf-8") as f:
        f.write(service_unit())
    for cmd in (["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "watch"]):
        ok, said = _svc_run(cmd)
        if not ok:
            return False, [f"Wrote {P['file']}, but {' '.join(cmd)} failed: {said}", "Run it by hand once the problem above is fixed."]
    out.append(f"Added {P['file']}: Piquet comes back if it stops. Its log: journalctl --user -u watch")
    # Without lingering, a user's services stop at log out and wait for the next log in.
    user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    ok, _ = _svc_run(["loginctl", "enable-linger", user]) if user else (False, "")
    out.append("It also starts when the machine boots, before anyone logs in." if ok else
               f"To have it start at boot before anyone logs in, run once: sudo loginctl enable-linger {user or '$USER'}")
    return True, out


def service_start_steps():
    """How to start the registered service now: a list of (commands to try in turn until one works, must work)."""
    P = service_paths()
    if P["kind"] == "task":
        return [([["schtasks", "/Run", "/TN", WIN_TASK]], True)]
    if P["kind"] == "launchd":
        dom = f"gui/{os.getuid()}"
        return [([["launchctl", "bootout", dom, P["file"]]], False),
                ([["launchctl", "bootstrap", dom, P["file"]], ["launchctl", "load", "-w", P["file"]]], True)]
    return [([["systemctl", "--user", "start", "watch"]], True)]


def service_start_text():
    """The start command to type by hand."""
    return " ; ".join(" ".join(f'"{a}"' if " " in a else a for a in alts[0]) for alts, must in service_start_steps() if must)


def service_start():
    """Starts the registered service now. (worked, what went wrong)."""
    for alts, must in service_start_steps():
        said = ""
        for cmd in alts:
            ok, said = _svc_run(cmd)
            if ok:
                break
        else:
            if must:
                return False, said
    return True, ""


def install_service():
    """Puts Piquet in as a service for this user and starts it. (worked, lines to print): what was done, and any step
    to do by hand. From the command line; the app's button hands over to it instead (service_handover)."""
    prev = service_keep_prev()
    ok, out = service_register()
    if not ok:
        if prev:
            os.replace(prev, service_paths()["file"])
        return ok, out
    ok, said = service_start()
    if not ok:
        back, said2 = service_put_back(prev)
        return False, out + [f"It did not start: {said}"] + (["The previous service definition is back and running."] if back else
                                                               [f"Try: {service_start_text()}"] + ([f"Putting the previous one back failed too: {said2}"] if prev else []))
    if prev and os.path.exists(prev):
        os.remove(prev)
    take = f'{"py" if WINDOWS else "python3"} intel.py uninstall-service'
    return True, out + ["Started it now.", f"Take it away with: {take}"]


# The helper the app leaves behind when it hands over to the service: it waits for the port to be free (this copy has
# left), then starts the service and writes what happened. Run as python -I -c, so nothing nearby is imported.
_HANDOVER = r"""
import json, socket, subprocess, sys, time
a = json.loads(sys.argv[1])
end, free = time.time() + 30, False
while time.time() < end and not free:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if not a["win"]:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((a["host"], a["port"]))
        free = True
    except OSError:
        time.sleep(0.5)
    finally:
        s.close()
lines = [] if free else ["The port was still in use after 30 seconds; starting anyway."]
ok = True
for alts, must in a["steps"]:
    done = False
    for cmd in alts:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            lines.append(" ".join(cmd) + f": {r.returncode} {(r.stderr or r.stdout or '').strip()[:300]}")
            done = r.returncode == 0
        except Exception as e:
            lines.append(" ".join(cmd) + f": {e}")
        if done:
            break
    if must and not done:
        ok = False
if not ok and a.get("prev"):
    import os
    try:
        os.replace(a["prev"], a["file"])
        for cmd in a.get("reload", []):
            subprocess.run(cmd, capture_output=True, timeout=60)
        for alts, must in a["steps"]:
            for cmd in alts:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if r.returncode == 0:
                    break
        lines.append("The new service did not start; the previous definition was put back and started.")
    except Exception as e:
        lines.append(f"Putting the previous definition back failed: {e}")
elif ok and a.get("prev"):
    import os
    try:
        os.remove(a["prev"])
    except OSError:
        pass
lines.append("Started." if ok else "Did not start.")
with open(a["log"], "a", encoding="utf-8") as f:
    f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " | ".join(lines) + "\n")
"""


def service_handover_log():
    return os.path.join(DATA, "logs", "handover.log")


def service_state():
    """What the System page offers for running Piquet as a service: state is machine (the Pi's own unit), unsupported,
    running (this copy is the service), installed (a service is set up, this copy was started by hand) or off."""
    P = service_paths()
    if P["kind"] == "systemd" and os.path.exists(SYS_UNIT):
        st = "machine"
    elif P["kind"] == "systemd" and not shutil.which("systemctl"):
        st = "unsupported"
    elif started_by_service():
        st = "running"
    elif service_installed():
        st = "installed"
    else:
        st = "off"
    return {"state": st, "kind": P["kind"], "file": P["file"], "start": service_start_text(),
            "run": f'"{sys.executable}" "{ENTRY}" run'}


def service_handover():
    """The Install as a service button: registers the service, leaves a helper to start it once this copy has let go of
    the port, and exits. (worked, what to show)."""
    st = service_state()
    if st["state"] in ("machine", "unsupported", "running"):
        return False, {"error": {"machine": f"{SYS_UNIT} already runs Piquet for the whole machine.",
                                 "unsupported": "This system has no systemd. Add Piquet to its startup list by hand.",
                                 "running": "Piquet already runs as a service."}[st["state"]]}
    prev = service_keep_prev()
    ok, lines = service_register()
    if not ok:
        if prev:
            os.replace(prev, service_paths()["file"])
        return False, {"error": " ".join(lines)}
    log_path = service_handover_log()
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    host = CFG.get("host", "0.0.0.0")
    arg = json.dumps({"host": host, "port": CFG.get("port", 8787), "win": WINDOWS, "log": log_path,
                      "steps": [[alts, must] for alts, must in service_start_steps()],
                      "prev": prev, "file": service_paths()["file"], "reload": service_reload_steps()})
    extra = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS
             else {"start_new_session": True})
    try:
        subprocess.Popen([sys.executable, "-I", "-c", _HANDOVER, arg], cwd=DATA, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
    except OSError as e:
        return False, {"error": f"Could not start the handover: {e}"}
    record("system", "service", "info", f"{APP} handing over to its service: " + " ".join(lines))
    _flush_and_exit(0)
    return True, {"lines": lines, "log": log_path, "start": st["start"]}


def service_remove():
    """The Remove service button. When this copy is the service, it takes the service out and stops Piquet; started by
    hand, it takes the service out and keeps running. (worked, what to show)."""
    st = service_state()
    if st["state"] == "machine":
        return False, {"error": f"{SYS_UNIT} is the machine's: sudo systemctl disable --now watch"}
    if st["state"] not in ("running", "installed"):
        return False, {"error": "No service to remove."}
    stop = st["state"] == "running"
    ok, lines = uninstall_service(self_stop=stop)
    record("system", "service", "info", " ".join(lines))
    if stop:
        _flush_and_exit(0)
    return ok, {"lines": lines, "stopped": stop, "run": st["run"]}


def uninstall_service(self_stop=False):
    """Takes the service out again. (worked, lines to print). Piquet's files and data stay. self_stop: this copy is the
    service and exits itself afterwards, so nothing is stopped that would end it before the files are gone."""
    P = service_paths()
    if P["kind"] == "task":
        if not self_stop:
            _svc_run(["schtasks", "/End", "/TN", WIN_TASK])
        ok, said = _svc_run(["schtasks", "/Delete", "/TN", WIN_TASK, "/F"])
        msg = [f"Removed the task {WIN_TASK}." if ok else f"No task {WIN_TASK} to remove ({said})."]
    elif P["kind"] == "launchd":
        ok = os.path.exists(P["file"])
        if ok and not self_stop:
            if not _svc_run(["launchctl", "bootout", f"gui/{os.getuid()}", P["file"]])[0]:
                _svc_run(["launchctl", "unload", "-w", P["file"]])
        msg = [f"Removed the launch agent {MAC_AGENT}." if ok else "No launch agent to remove."]
    else:
        ok = os.path.exists(P["file"])
        if ok:
            _svc_run(["systemctl", "--user", "disable"] + ([] if self_stop else ["--now"]) + ["watch"])
        msg = [f"Removed {P['file']}." if ok else "No user service to remove."
               + (f" {SYS_UNIT} is the machine's: sudo systemctl disable --now watch" if os.path.exists(SYS_UNIT) else "")]
    if P["kind"] != "task" and os.path.exists(P["file"]):
        os.remove(P["file"])
        if P["kind"] == "systemd":
            _svc_run(["systemctl", "--user", "daemon-reload"])
    if self_stop and P["kind"] == "launchd":
        # Last, as it ends this copy: KeepAlive would otherwise bring it straight back.
        threading.Timer(1.5, lambda: _svc_run(["launchctl", "bootout", f"gui/{os.getuid()}/{MAC_AGENT}"])).start()
    return ok, msg + ["Piquet's files and data are left as they are."]


def service_label():
    """What runs this copy, for the System page."""
    if not started_by_service():
        return "manual"
    return "task" if WINDOWS else "launchd" if MAC else "systemd"


def service_installed():
    """Whether a service or task starts Piquet here."""
    if WINDOWS:
        return autostart_windows()
    return running_as_service() or os.path.exists(service_paths()["file"]) or (not MAC and os.path.exists(SYS_UNIT))


class RotatingLog:
    """Where a service's console lines go when it has no console (a Windows task, a launch agent): a file
    that starts afresh at LOG_MB, keeping the last LOG_KEEP. Anything that cannot be written is let go."""

    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.path, self.lock, self.f = os.path.join(folder, "piquet.log"), threading.Lock(), None
        self._open()

    def _open(self):
        self.f = open(self.path, "a", encoding="utf-8", errors="replace")

    def write(self, s):
        with self.lock:
            try:
                if self.f.tell() and self.f.tell() + len(s) > LOG_MB * 1_000_000:
                    self.f.close()
                    for i in range(LOG_KEEP - 1, 0, -1):
                        a, b = f"{self.path}.{i}", f"{self.path}.{i + 1}"
                        if os.path.exists(a):
                            os.replace(a, b)
                    os.replace(self.path, self.path + ".1")
                    self._open()
                self.f.write(s)
            except (OSError, ValueError):
                pass
        return len(s)

    def flush(self):
        try:
            self.f.flush()
        except (OSError, ValueError):
            pass

    def isatty(self):
        return False


def service_logging():
    """A service with no console writes its lines to a log file that rotates. Under systemd the journal has them."""
    if "--service" in sys.argv[2:] or sys.stdout is None:
        folder = service_paths()["log"] or os.path.join(DATA, "logs")
        sys.stdout = sys.stderr = RotatingLog(folder)


def tool_install(iid):
    """The steps that put in Sherlock and Maigret, or theHarvester: [(as root, command)], or None when Piquet
    cannot do it here. pipx installs for this user, so only pipx itself needs sudo (on Linux with apt). On a Mac or
    Windows Piquet uses pipx when it is already there and never installs pipx itself; theHarvester is left out on
    Windows (instance.tool_support)."""
    from piquet.instance import tool_support  # imported when called: defined later
    if iid == "harvester" and not tool_support("harvester")[0]:
        return None
    steps = []
    if not shutil.which("pipx"):
        if WINDOWS or MAC or not shutil.which("apt-get"):
            return None
        steps.append((True, ["apt-get", "install", "-y", "pipx"]))
    pipx = shutil.which("pipx") or "/usr/bin/pipx"
    if iid == "usernames":
        steps += [(False, [pipx, "install", n]) for t, n in (("sherlock", "sherlock-project"), ("maigret", "maigret")) if not tool_bin(t)]
    elif iid == "harvester":
        if not (WINDOWS or MAC) and shutil.which("apt-cache") and subprocess.run(["apt-cache", "show", "theharvester"], capture_output=True, timeout=20).returncode == 0:
            return [(True, ["apt-get", "install", "-y", "theharvester"])]
        steps.append((False, [pipx, "install", "git+https://github.com/laramies/theHarvester.git"]))
    return steps or None


def setup_install(iid):
    """Install one missing app with passwordless sudo, in the background. Returns an error or None."""
    steps = None
    if iid in ("usernames", "harvester"):
        steps = tool_install(iid)
        if not steps:
            return "Piquet cannot install that here. Use the command shown."
        cmd, mb = steps[0][1], {"usernames": 60, "harvester": 80}[iid]
        if any(root for root, _ in steps) and not can_sudo():
            return "Piquet cannot use sudo without a password here. Run the command shown in a terminal."
    elif iid == "chromium":
        _, cmd, mb = chrome_install()
    elif iid == "git":
        cmd, mb = (["apt-get", "install", "-y", "git"] if shutil.which("apt-get") else None), 10
    elif iid == "speech":
        mb = 500
        if WINDOWS or MAC:
            # No sudo: winget and Homebrew install for this user, and the rest goes in Piquet's own models folder.
            cmd = [sys.executable, os.path.join(ROOT, "deploy", "install-whisper.py")]
            steps = [(False, cmd)]
        else:
            cmd = ["bash", os.path.join(ROOT, "deploy", "install-whisper.sh")] if shutil.which("apt-get") else None
    else:
        return "Piquet cannot install that itself. Use the command shown."
    if not cmd:
        return "Piquet cannot install that here. Use the command shown."
    if not steps and not can_sudo():
        return "Piquet cannot use sudo without a password here. Run the command shown in a terminal."
    steps = steps or [(True, cmd)]
    if (SETUP_JOBS.get(iid) or {}).get("state") == "running":
        return "Already installing."
    why = budget_blocks()
    if why:
        return why
    st = budget_state()
    left = min([x for x in (st["month_cap"] - st["month"] if st["month_cap"] else None,
                            st["day_cap"] - st["day"] if st["day_cap"] else None) if x is not None], default=None)
    if st["strict"] and left is not None and mb * 1e6 > left:
        # apt downloads outside Piquet's meter, so a strict cap is checked before it starts, not during.
        return (f"Installing {iid} downloads about {mb} MB and only {max(0, left) / 1e6:.0f} MB is left under the "
                "strict data cap. Raise the cap or install it after the cap resets.")

    def run():
        SETUP_JOBS[iid] = {"at": time.time(), "state": "running", "out": ""}
        record("system", "setup", "info", f"Installing {iid}: " + " && ".join(("sudo " if root else "") + " ".join(c) for root, c in steps))
        try:
            out, ok = "", True
            for root, c in steps:
                if root and c[0] == "apt-get":
                    subprocess.run(["sudo", "-n", "apt-get", "update", "-qq"], capture_output=True, timeout=600)
                n0, t0 = net_bytes(), time.time()
                r = subprocess.run((["sudo", "-n"] if root else []) + c, capture_output=True, text=True, timeout=1800,
                                   env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"))
                out += r.stdout + r.stderr
                # What the installer downloaded, from the machine's counters, in the network log.
                n1 = net_bytes()
                net_note({"method": "INSTALL", "url": " ".join(c)[:300], "site": c[0].rsplit("/", 1)[-1].rsplit("\\", 1)[-1],
                          "ok": r.returncode == 0, "status": r.returncode, "bytes": max(0, n1 - n0) if n0 is not None and n1 is not None else 0,
                          "fields": "", "err": "" if r.returncode == 0 else (r.stderr or r.stdout or "").strip()[-200:], "t": t0}, "app")
                if r.returncode != 0:
                    ok = False
                    break
            SETUP_JOBS[iid] = {"at": time.time(), "state": "done" if ok else "failed", "out": out[-800:]}
        except Exception as e:
            ok = False
            SETUP_JOBS[iid] = {"at": time.time(), "state": "failed", "out": str(e)[:400]}
        _BROWSER.clear()
        record("system", "setup", "ok" if ok else "fail", f"{iid} {'installed' if ok else 'did not install'}", SETUP_JOBS[iid]["out"])
    threading.Thread(target=run, daemon=True).start()
    return None


def boot_seconds():
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


HEAVY_TASKS = ("traces", "tier2", "promote", "walled", "topics", "social")


def rate_view():
    """Every outside service that limits how often Piquet may ask, with where it stands now."""
    now = time.time()
    hour = [x for x in GDOC_LOG if now - x[0] < 3600]
    gap, base = gdoc_gap(), CFG.get("gdelt", {}).get("search_gap_seconds", 8)
    pc = push_counts()
    soc = kv_get("social_state", {}) or {}
    accts = {a["feed"]: a for a in kv_get("social", []) or []}
    held = [{"name": f"{accts[f]['platform']} {accts[f]['handle']}", "left": int(st["until"] - now)}
            for f, st in soc.items() if f in accts and st.get("until", 0) > now]
    reqs = [t for t in req_stamps() if now - t < 3600]
    short = [t for t in SHORT["times"] if now - t < 3600]
    rows = [
        {"name": "GDELT searches", "rule": f"One every {gap} s" + (f" (normally {base} s, raised after a refusal and easing back over the hour)" if gap > base else "")
                + "; after a refusal every search waits 1, then 2, 4 and up to 10 minutes. The same search within the hour reuses the last answer",
         "used": f"{len(hour)} in the last hour" + (f", {sum(1 for x in hour if not x[1])} refused or failed" if any(not x[1] for x in hour) else ""),
         "wait": int(gdelt_cooling()),
         "note": "Topics, your pages, Religion and Sports picks, flags, traces and Who is reporting share this one queue. Story traces and picks skip their search while GDELT is cooling down."},
        {"name": "GDELT files", "rule": f"A 3 MB file every 15 minutes; a pull fills the gap back {usage_cfg()['gdelt_hours']} hours at most",
         "used": f"last pull {ago_text(kv_get('task:gdelt') or 0) if kv_get('task:gdelt') else 'not yet'}", "wait": 0, "note": ""},
        {"name": "ntfy pushes", "rule": f"At most {pc['per_hour']} in any hour and {pc['per_day']} a day (from midnight), 1.2 s apart; a refusal holds every push as long as ntfy asks",
         "used": f"{pc['hour']} this hour, {pc['day']} today", "wait": pc["hold"], "note": ""},
        {"name": "Phone brief requests", "rule": f"At most {REQ_MAX_PER_HOUR} an hour", "used": f"{len(reqs)} this hour", "wait": 0, "note": ""},
        {"name": "Short links", "rule": f"At most {SHORT_PER_HOUR} an hour (is.gd and TinyURL), only when short links are on",
         "used": f"{len(short)} this hour", "wait": 0, "note": ""},
        {"name": "Reddit", "rule": f"Each account at most every {REDDIT_GAP // 3600} h, {REDDIT_MAX} accounts; 6 h rest after a refusal",
         "used": f"{sum(1 for a in accts.values() if a['platform'] == 'Reddit')} followed", "wait": max([h["left"] for h in held if h["name"].startswith("Reddit")] or [0]),
         "note": ", ".join(f"{h['name']} rests {h['left'] // 60} min" for h in held)},
        {"name": "X, Threads and Facebook", "rule": f"Each account at most every {CHROME_SOCIAL_GAP // 3600} h in Chrome, {CHROME_SOCIAL_MAX} accounts",
         "used": f"{sum(1 for a in accts.values() if a['platform'] in ('X', 'Threads', 'Facebook'))} followed", "wait": 0, "note": ""},
        {"name": "News sites", "rule": f"At most {NET_SLOTS.cap()} connections in all, {CFG.get('per_site_parallel', 2)} a site, {CFG.get('delay_seconds', 1.0)} s between a site's batches; "
                                       "a site that answers 429 or 503 rests as long as it asks (5 to 60 min)",
         "used": f"{sum(1 for t in HOST_COOL.values() if t > now)} resting now", "wait": 0,
         "note": ", ".join(f"{h} {int(t - now) // 60 + 1} min" for h, t in sorted(HOST_COOL.items(), key=lambda x: -x[1]) if t > now)[:400]},
        {"name": "Bing News", "rule": "Searches 2 s apart; a refusal rests the site like any other", "used": "", "wait": max(
            [int(t - now) for h, t in HOST_COOL.items() if t > now and ("google" in h or "bing" in h)] or [0]), "note": ""},
    ]
    return rows


def bw_view():
    """The System page's bandwidth gauge: since Piquet started, since the machine booted, the rate
    now and at its peak, five-minute history, and this cycle and today against the caps."""
    u = usage_cfg()
    st = budget_state(u)
    now = time.time()
    rec = [x for x in BW["recent"] if now - x[0] <= 60]
    span = max(2, now - rec[0][0]) if rec else 60
    c = net_counters()
    series = list(BW["series"]) + ([BW["cur"]] if BW["cur"] else [])
    return {"started": STARTED, "uptime": now - STARTED, "boot": boot_seconds(), "whole_machine": c is not None,
            "since_start": dict(BW["tot"]), "since_boot": {"rx": c[0], "tx": c[1]} if c else None,
            "rate": sum(x[1] for x in rec) / span, "rate_piquet": sum(x[2] for x in rec) / span,
            "peak": BW["peak"], "peak_at": BW["peak_at"], "series": series[-576:],
            "budget": {**st, "month_gb": round(st["month"] / 1e9, 3), "day_gb": round(st["day"] / 1e9, 3),
                       "projected_gb": round(st["projected"] / 1e9, 2)},
            "blocked": BW["block"], "caps": {k: u[k] for k in ("budget_gb", "day_gb", "strict", "cycle_day", "warn_pct")},
            "host": host_view(), "rates": rate_view()}


def article_rates():
    """New articles an hour from core and discovered sites, over the last two days."""
    c = db()
    out = {}
    for tier, default in ((1, 1650.0), (2, 10.0)):
        n, first = c.execute("SELECT COUNT(*), MIN(fetched) FROM articles WHERE tier=? AND fetched>=?",
                             (tier, time.time() - 48 * 3600)).fetchone()
        hours = (time.time() - first) / 3600 if first else 0
        out[tier] = n / hours if hours >= 6 else default
    return out


def usage_model(u, p):
    """Megabytes a run of each pull is expected to take under settings u, before any measurement."""
    if not REG.by_name:
        REG.load()
    nb = max(1, len(pull_briefs(u)))
    t1_all = REG.tier(1)
    t1 = [s for s in t1_all if in_scope(s, u, p)]
    t2 = [s for s in REG.tier(2) if in_scope(s, u, p)]
    rate = article_rates()
    enrich_mb = (ENRICH_HEADLINES_ONLY if u["headlines_only"] else CFG.get("gdelt", {}).get("enrich_budget", 150)) \
        * ART_MB if u["enrich"] else 0
    # With headlines only, article pages are opened only for sites with no feed: about a quarter.
    art_share = 0.25 if u["headlines_only"] else 1
    topics, mods = len(all_topics()), len(enabled_modules(p))
    # Each Religion or Sports pick and the Politics flags run their own searches, about a page's worth.
    mods += sum(len(interest_picks(k, p)) for k in ("religion", "sports") if k in enabled_modules(p)) \
        + bool("politics" in enabled_modules(p) and pol_cfg(p)["flags"])
    gap = lambda ev: 24 / nb if ev == "brief" else ev / 60
    model = {
        # CVEs ride with the core crawl: NVD's critical list twice (a few KB to 0.3 MB), and CISA's list,
        # 1.8 MB about once a day when it changes and a few bytes when it has not.
        "tier1": lambda ev: len(t1) * 1.1 * SEED_MB + enrich_mb + art_share * ART_MB * min(
            len(t1) * min(u["per_site"], 25), rate[1] * len(t1) / max(1, len(t1_all)) * gap(ev))
        + 0.3 + 1.8 * min(1, gap(ev) / 24),
        "tier2": lambda ev: len(t2) * SEED_MB + ART_MB * min(len(t2) * min(u["per_site"], 10), rate[2] * gap(ev)),
        "gdelt": lambda ev: (len(gdelt_search_terms()) * SEARCH_MB if u["gdelt_via"] == "search"
                             else min(gap(ev) * 4, u["gdelt_hours"] * 4) * GKG_MB) + enrich_mb,
        "chrome": lambda ev: u["chrome_pages"] * CHROME_MB,
        "topics": lambda ev: topics * (SEARCH_MB + 20 * ART_MB) + enrich_mb * (topics > 0)
        + (len(t1_all) * 1.1 * SEED_MB if u["topic_scan"] and topics else 0),
        "walled": lambda ev: 3.0,
        "wire": lambda ev: 2.0,
        "shows": lambda ev: 0.03 * len(show_list()) + (show_audio_mb() * gap(ev) / 720 if speech_engine() or browser_bin() else 0),
        "cip": lambda ev: 6.0,
        # The calendars, about half a megabyte once a day, ride with the official feeds.
        # With a FIRMS map key, each theater's heat spots twice a day ride with them too.
        "official": lambda ev: 0.3 + 0.5 * min(1, gap(ev) / 24) + (firms_mb() * min(1.0, gap(ev) / 12) if free_key("firms") else 0)
        + ((JS_INDEX_MB + 0.1) * min(1, gap(ev) / 24) if plugins().get("pla", True) else 0)
        + (IODA_MB * 8 * min(1, gap(ev) / 24) if plugins().get("ioda", True) else 0)
        + (ADV_MB * min(1, gap(ev) / 24) if plugins().get("adv", True) else 0)
        + ((UNSC_MB + UNSC_VETO_MB / 7) * min(1, gap(ev) / 24) if plugins().get("unsc", True) else 0)
        + (HUM_MB / 7 * min(1, gap(ev) / 24) if plugins().get("hum", True) else 0)
        + ((TFR_MB * 96 + TFR_DETAIL_MB * 20) * min(1, gap(ev) / 24) if plugins().get("tfr", True) else 0)
        + (sat_kb() / 1000 * min(1, gap(ev) / 24) if sat_on() else 0),
        # The election results ride with Politics: about a quarter of a megabyte a read.
        "modules": lambda ev: ((1.0 + 3.0 * mods + enrich_mb) if mods else 0.2) + (0.25 if "politics" in enabled_modules(p) else 0),
        "promote": lambda ev: CFG.get("promote_per_cycle", 20) * SEED_MB * 1.5,
        "ao": lambda ev: 0.15 * len(ao_queries(p)) + (0.3 if POL_STATES.get(p.get("state") or "") else 0),
        "feeds": lambda ev: 0.5,
        "traces": lambda ev: sum(t["est_mb"] for t in traces_list() if t["status"] == "active"),
        "focus": lambda ev: sum(focus_estimate(d) for d in dossiers() if d["active"] and focus_on(d)),
        "profiles": lambda ev: sum(entity_keep_mb(e) + rec_keep_mb(e) * (ev or 60) / (30 * 1440) for e in (json.loads(x) for (x,) in db().execute("SELECT data FROM entities"))
                                   if (e.get("keep") or {}).get("on")),
        "baseline": lambda ev: len(load_theaters()) * SEARCH_MB,
        "commands": lambda ev: com_estimate(ev),
        # Near home a layer's answer is a few KB; the NWS and outage feeds a little more.
        "tripwires": lambda ev: (lambda want: 0.012 * sum(1 for L in kv_get("cip_layers", {}).get("layers", []) if trip_kind(
            {"layer": L["title"], "s2": L["s2"], "kind": "hazard" if L["hazard"] else "incident"}) in want)
            + 0.15 * len(want & {"weather", "power"}))({k for d in trip_dossiers() for k in d["filter"]["trip_layers"]}),
        "social": lambda ev: sum(4.0 * min(1, (ev if isinstance(ev, int) else 720) / 360)
                                 if a["platform"] in ("X", "Threads", "Facebook") else 0.08
                                 for a in kv_get("social", []) or []),
        # A plain tracker is a feed or one page; X and walled pages go through Chrome at most every 6 hours.
        "trackers": lambda ev: sum(CHROME_MB * min(1, (ev if isinstance(ev, int) else 720) / 360)
                                   if t["how"] == "x" or t.get("chrome") else 0.3 for t in load_trackers()),
    }
    # Chrome's sizes are whole page loads as the machine counted them, and traces and focus price
    # their own framing; the rest are bodies, framed here.
    return {k: f if k in ("chrome", "trackers", "social", "shows", "traces", "focus", "profiles") else (lambda f: lambda ev: f(ev) * FRAMING)(f)
            for k, f in model.items()}, (t1, t1_all, t2)


# What runs besides the pulls, a day: (key, label, what it is).
USAGE_SIDE = [
    ("pictures", "Pictures", "Flash and Immediate events' pictures, fetched once each for the PDFs and the app"),
    ("phones", "Phones", "Pushes and their attachments, email and texts, and the check for commands sent from phones every minute"),
    ("app", "What you press", "Event buttons, searches, discovering outlets and the like, only when you press them"),
    ("radio", "Radio", "The stations you listen to, counted byte by byte as they come in"),
    ("other", "Everything else", "Short links, flags and the rest Piquet fetches outside a pull"),
]


def side_model(u, p):
    """Megabytes a day each kind of traffic outside the pulls is expected to take, before measuring."""
    nb = max(1, len(pull_briefs(u)))
    ds = [d for d in dossiers() if d["active"] and d["topic"]]
    # A brief's attachment: the PDF, with its pictures, or the text file; a sealed dossier gets text.
    att = lambda d: 0 if not d["format"]["attach"] else 0.03 if d["encrypt"].get("on") or d["format"]["attach_as"] == "text" \
        else 0.3 + IMG_PER_DOC * (PIC_LIGHT_MB if u.get("pic_light") else PIC_MB) / 2
    briefs = sum(len(d["sends"]["briefs"]) / max(1, len(BRIEF_NAMES)) * nb * (REQ_MB + att(d)) for d in ds if wants(d, "brief"))
    alerts = sum(8 * (REQ_MB + 0.004) for d in ds if wants(d, "alert"))
    polls = 1440 * (REQ_MB + 0.0005) if any(d["req_topic"] and d["sends"]["requests"] for d in ds) else 0
    return {"pictures": nb * IMG_PER_DOC / 2 * (PIC_MB + ART_MB / 2), "phones": briefs + alerts + polls,
            "app": 0.0, "radio": radio_month_mb() / 30, "other": 0.3}


RUNS_WEEK = 7


def usage_estimate(u=None, p=None):
    """Megabytes a run and gigabytes a month for each pull, then what runs besides them.
    basis: "measured" is the average of this pull's runs on these settings (two or more); "calibrated"
    is the model scaled by how its runs on other settings compared with the model there; "estimate"
    is the model alone, before anything is measured."""
    u, p = u or usage_cfg(), p or profile()
    nb = max(1, len(pull_briefs(u)))
    runs = [r for r in kv_get("usage_runs", []) or [] if r.get("m") == 2]
    model, (t1, t1_all, t2) = usage_model(u, p)
    per_month = lambda ev: 0 if not ev else nb * 30 if ev == "brief" else 30 * 1440 / ev
    other_models = {}

    def model_at(name, r):
        """The model for a past run, on the settings it ran with."""
        k = (r.get("per_site"), r.get("headlines_only", False), r.get("gdelt_hours"), r.get("gdelt_via", "files"))
        if k not in other_models:
            other_models[k] = usage_model(dict(u, per_site=k[0] or u["per_site"], headlines_only=k[1],
                                               gdelt_hours=k[2] or u["gdelt_hours"], gdelt_via=k[3]), p)[0]
        return other_models[k][name](r.get("every")) if r.get("every") else 0

    rows, total = [], 0.0
    # How often each pull really ran over the last week. Besides its schedule, a pull runs when a brief
    # retries one that failed, a phone asks for a fresh brief, or someone presses Refresh, so the month
    # is priced at whichever is more: the schedule, or what the week shows.
    week = time.time() - RUNS_WEEK * 86400
    logged = [r for r in runs if r["t"] >= week]
    span_days = (time.time() - min(r["t"] for r in logged)) / 86400 if logged else 0
    ran = Counter(r["task"] for r in logged)
    for name, label, _, what in USAGE_ROWS:
        ev = u["every"][name]
        n = per_month(ev)
        if name == "chrome":
            # Chrome only runs inside a core crawl, so never more often than one.
            n = 0 if not u["chrome_pages"] or not u["every"]["tier1"] else min(n, per_month(u["every"]["tier1"]))
        runs_basis = "schedule"
        if ev and span_days >= 2 and ran[name] / span_days * 30 > n:
            n, runs_basis = ran[name] / span_days * 30, "measured"
        # Audio comes down on the show worker, outside the task's run, so a run measures only the feeds.
        mine = [r for r in runs if r["task"] == name and name != "shows"]
        same = [r for r in mine if r.get("every") == ev
                and (name not in ("tier1", "tier2") or r.get("per_site") == u["per_site"])
                and (name not in ("tier1", "tier2", "ao") or r.get("headlines_only", False) == u["headlines_only"])
                and (name != "gdelt" or (r.get("gdelt_hours") == u["gdelt_hours"]
                                         and r.get("gdelt_via", "files") == u["gdelt_via"]))][-10:]
        if len(same) >= 2:
            mb, basis = sum(r["bytes"] for r in same) / len(same) / 1e6, "measured"
        elif name not in model:
            # A pull added without a size model counts as nothing rather than breaking every caller.
            mb, basis = 0.0, "unknown"
        elif not ev:
            mb, basis = 0.0, "estimate"
        else:
            mb, basis = model[name](ev), "estimate"
            ref = [(r["bytes"] / 1e6, model_at(name, r)) for r in mine[-10:]]
            ref = [(m, e) for m, e in ref if e > 0]
            if len(ref) >= 2:
                mb *= max(0.25, min(4.0, sum(m for m, _ in ref) / sum(e for _, e in ref)))
                basis = "calibrated"
        gb = mb * n / 1000
        total += gb
        rows.append({"task": name, "label": label, "what": what, "every": ev, "runs": round(n, 1), "runs_basis": runs_basis,
                     "mb_run": round(mb, 1), "gb_month": round(gb, 2), "basis": basis})
    # The sites picked for Chrome run with each core crawl, at what each one measured.
    picked = chrome_picked(u)
    if picked:
        blog, health = kv_get("browser_log", {}) or {}, kv_get("health", {}) or {}
        mine = [x for x in picked if x in REG.by_name and needs_chrome(x, health.get(x, {}), blog.get(x, {}))]
        mb = sum(chrome_site_mb(x, blog)[0] for x in mine[:CHROME_SITES_MAX])
        n = crawl_runs_month(u)
        total += mb * n / 1000
        rows.append({"task": "chrome_sites", "label": "Chrome for sites you picked", "fixed": True,
                     "what": f"{len(mine)} walled site{'s' if len(mine) != 1 else ''} you picked, opened in Chrome with each core crawl",
                     "every": u["every"]["tier1"], "runs": round(n, 1), "mb_run": round(mb, 1),
                     "gb_month": round(mb * n / 1000, 2), "basis": "measured" if any(
                         chrome_site_mb(x, blog)[1] == "measured" for x in mine) else "estimate"})
    # Besides the pulls: measured a day over the full days logged (two or more), else the model.
    full = kinds_days()
    side = side_model(u, p)
    for key, label, what in USAGE_SIDE:
        if key == "pictures" and not u["pictures"]:
            mb, basis = 0.0, "off"
        elif len(full) >= 2:
            mb, basis = sum(d.get(key, 0) for d in full) / len(full) / 1e6, "measured"
        else:
            mb, basis = side[key], "estimate"
        total += mb * 30 / 1000
        rows.append({"task": key, "label": label, "what": what, "side": True, "every": None, "runs": 30,
                     "mb_run": round(mb, 1), "gb_month": round(mb * 30 / 1000, 2), "basis": basis})
    return {"rows": rows, "total_gb": round(total, 1),
            "sites": {"core": len(t1), "core_all": len(t1_all), "discovered": len(t2)}}


# ---------------------------------------------------------------- asking before data is spent
# Every Update, Refresh and Pull pressed in the app, a topic or a dossier focus picked, a page or a source
# turned on: before it runs, the app shows what it will download and asks. Scheduled pulls do not ask.
ASK_UPDATE_MB = {"check": 0.05, "update": 1.5}   # asking GitHub for news of a version; fetching one


def runs_month(ev, u):
    return 0 if not ev else max(1, len(pull_briefs(u))) * 30 if ev == "brief" else 30 * 1440 / ev


PIQB_PAGE_MB = 0.25          # one source page read for PIQB, its text kept


def data_ask(what, q, b=None):
    """What one action pressed in the app will download: its lines, the total, what it adds a month when it
    keeps running, the cost at the reader's price per GB, and whether it fits under the caps."""
    from piquet.scheduler import pull_label  # imported when called: defined later
    b = b or {}
    g = lambda k, d="": (q.get(k) or [d])[0]
    u, p = usage_cfg(), profile()
    rows = {r["task"]: r for r in usage_estimate(u, p)["rows"]}
    model = usage_model(u, p)[0]
    lines, month, title = [], 0.0, ""

    def pull(name, share=1.0, label=None):
        r = rows.get(name) or {}
        ev = u["every"].get(name)
        # A pull set to off still costs what a run of it would; its model at an hourly pace.
        mb = r.get("mb_run") if r.get("mb_run") else model[name](ev or 60) if name in model else 0.0
        lines.append({"label": label or pull_label(name), "mb": round(mb * share, 2), "basis": r.get("basis") if r.get("mb_run") else "estimate"})

    if what == "stack":
        from piquet.stack import sw_estimate
        e = sw_estimate()
        lines, month, title = e["lines"], e["month_gb"] * 1000, e["title"]
    elif what == "task" and g("task") == "stack":
        from piquet.stack import sw_estimate
        e = sw_estimate()
        lines, month, title = e["lines"], e["month_gb"] * 1000, e["title"]
    elif what == "task":
        name = g("task", "tier1")
        if name == "all":
            title = "Refresh everything"
            for n in NEWS_PULLS:
                pull(n)
        elif name == "modules" and g("pages"):
            on = enabled_modules(p)
            picked = [m for m in g("pages").split(",") if m in on]
            title = "Refresh " + ", ".join((module_def(m)["name"] if m in MODULES else m) for m in picked)
            for m in picked:
                pull("modules", 1 / max(1, len(on)), (module_def(m)["name"] if m in MODULES else m))
        elif name == "baseline" and g("theater"):
            title = "Establish baseline"
            lines.append({"label": "One search for the theater's figures to date", "mb": round(SEARCH_MB * FRAMING, 2), "basis": "estimate"})
        else:
            title = pull_label(name)
            pull(name)
    elif what in ("topic", "watch"):
        words = clean(g("q"))[:200]
        title = f"Topic: {words}" if words else "Topic"
        one = (SEARCH_MB + 20 * ART_MB) * FRAMING
        if what == "topic":
            lines.append({"label": "Search for it, then up to 20 of its articles", "mb": round(one, 2), "basis": "estimate"})
        if g("watch") == "1" or what == "watch":
            month = one * runs_month(u["every"].get("topics"), u)
    elif what == "trace":
        t = trace_get(g("id"))
        if not t:
            raise LookupError("No such trace")
        title = f"Run trace: {t['title']}"
        lines.append({"label": "Searches, new reports and re-reads due", "mb": trace_estimate(t, u), "basis": "estimate"})
    elif what == "trace_start":
        per = max(3, min(40, as_int(b.get("per_run"), 12)))
        try:
            fr = trace_frame_clean(b.get("frame"))
        except ValueError:
            fr = {"mode": "preset", "days": 7}
        t = {"per_run": per, "edits": bool(b.get("edits", True)), "docs": 0, "created": time.time(), "frame": fr, "covered": []}
        plan = trace_plan(t)
        n = sum(len(x[2]) for x in plan)
        lo, hi = trace_range(t)
        left = len(entity_windows(spans_gaps(max(lo, GDELT_START), min(hi, time.time()), []))) - len(plan)
        title = "Start trace: " + clean(str(b.get("title") or ", ".join(b.get("words") or [])))[:80]
        lines.append({"label": f"The first run: {n} search{'es' if n != 1 else ''} over {trace_frame_label(t).lower()} and reads {per} reports"
                               + (f"; {left} more window{'s' if left != 1 else ''} over the next runs" if left > 0 else ""),
                      "mb": round((SEARCH_MB * max(2, n) + ART_MB * per) * FRAMING, 2), "basis": "estimate"})
        month = trace_estimate(dict(t, covered=[[lo, time.time()]]), u) * runs_month(u["every"].get("traces"), u)
    elif what == "incbf":
        src = g("src")
        th = incbf_theaters(src)
        st = incbf_state()
        searches, days = incbf_plan([t["id"] for t in th], st if st.get("state") == "stopped" and st.get("src", "") == src else {})
        title = "Fill the last 180 days: " + (th[0]["name"] if src and len(th) == 1 else f"{len(th)} theaters")
        if searches:
            lines.append({"label": f"{len(searches)} GDELT search{'es' if len(searches) != 1 else ''}, a week and a theater each, over the last {INCBF_SEARCH_DAYS} days",
                          "mb": round(len(searches) * SEARCH_MB * FRAMING, 2), "basis": "estimate"})
        if days:
            lines.append({"label": f"{len(days)} of GDELT's daily event files, before that", "mb": round(len(days) * INCBF_FILE_MB * FRAMING, 1), "basis": "estimate"})
        if not lines:
            lines.append({"label": "Nothing left to fill", "mb": 0.0, "basis": "estimate"})
    elif what == "pastscan":
        day = lambda v, end=False: datetime.strptime(v, "%Y-%m-%d").replace(tzinfo=TZ).timestamp() + (86399 if end else 0) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v or "") else None
        lo, hi = day(g("from")), day(g("to"), True)
        if not lo or not hi:
            raise ValueError("Pick a month, a year or dates first.")
        title = "Fill this time"
        lines += past_estimate(g("kind"), g("key"), lo, min(hi, time.time()))
    elif what == "air":
        every = as_int(g("every"), 15)
        title = "Military aircraft (adsb.lol)"
        lines.append({"label": f"adsb.lol's list of military aircraft heard worldwide, every {every} minutes", "mb": round(air_kb() / 1000 * FRAMING, 3), "basis": "estimate"})
        month = air_month_mb(every)
    elif what == "offline":
        from piquet.mapstudio import off_plan  # imported when called: defined later
        box = [x for x in (g("box") or "").split(",") if x]
        P = off_plan({"state": g("state"), "base": g("base"), "zmax": as_int(g("zmax"), 12), "zmin": as_int(g("zmin"), 2), "box": box or None, "name": g("name")})
        title = f"Offline: {P['name']}"
        lines.append({"label": f"{P['tiles']:,} {'street' if P['base'] == 'street' else 'satellite'} map tiles, zoom {P['zmin']} to {P['zmax']}"
                      + (f", {P['have']:,} kept already" if P["have"] else "") + (f"; {P['free_mb']:,} MB free on Piquet's disk" if P["free_mb"] is not None else ""),
                      "mb": P["mb"], "basis": "estimate"})
    elif what == "elev":
        from piquet.mapstudio import ELEV_MAX, elev_kb  # imported when called: defined later
        n_ = max(2, min(ELEV_MAX, as_int(g("n"), 100)))
        title = "Elevation profile (OpenTopoData)"
        lines.append({"label": f"Heights at {n_} points along this route, from OpenTopoData's free public service (kept with the map, read once)", "mb": round(elev_kb(n_) / 1000 * FRAMING, 3), "basis": "estimate"})
    elif what == "sats":
        title = "Satellites (CelesTrak)"
        lines.append({"label": "CelesTrak's orbital elements and catalogue records for its military and navigation satellites, once a day (positions are worked out on each device)", "mb": round(sat_kb() / 1000 * FRAMING, 3), "basis": "estimate"})
        month = sat_month_mb()
    elif what == "maplive":
        # Measured: the size of this map's check now (what it gained in the last 2 minutes, at least a small answer),
        # and the CIP's own reports on the CIP page. All between Piquet and this device; Piquet downloads nothing more.
        src = g("src") or "x:world"
        try:
            kb = max(1.5, len(json.dumps(map_live(src, time.time() - 6 * 3600))) / 1000 / 180 + 1.0)
        except Exception:
            kb = 4.0
        if src.startswith("x:"):
            # The CIP's own reports and events come again only when the news picture or the CIP changed (about twice an
            # hour); a check that finds them the same is a few bytes.
            try:
                kb += len(json.dumps(cip_map(profile()))) / 1000 * 2 * MAP_LIVE_EVERY / 3600 + 0.1
            except Exception:
                kb += 15
        per_h = kb * 3600 / MAP_LIVE_EVERY / 1000
        title = "Live markers on this map"
        lines.append({"label": f"One check every {MAP_LIVE_EVERY // 60} minutes while the map is on screen, about {kb:,.0f} KB each: about {per_h:.1f} MB an hour, "
                               f"between Piquet and this device (Piquet downloads nothing more for it)", "mb": round(kb / 1000, 3), "basis": "estimate"})
        month = per_h * 24 * 30
    elif what == "geo":
        title = "Place names (GeoNames)"
        if os.path.exists(geo_path()):
            lines.append({"label": "GeoNames' towns, sorted again from the copy kept here", "mb": 0.0, "basis": "estimate"})
        else:
            lines.append({"label": "GeoNames' towns of 1,000 people or more, with their other names (cities1000), once", "mb": round(GEO_MB * FRAMING, 1), "basis": "estimate"})
    elif what == "pla":
        title = f"Taiwan's PLA reports, the last {PLA_FILL_DAYS} days"
        lines += pla_estimate()
    elif what == "balance":
        retry = g("only") == "failed"
        title = "Retry failed parts" if retry else "Military balance data" if bal_meta().get("on") else "Fill the military balance"
        lines += bal_estimate("failed" if retry else None)
        month = bal_month_mb()
    elif what == "strikes":
        from piquet.strikes import kaggle_estimate, s2_strikes_estimate  # imported when called: defined later
        title = "Strike counts: read the sources now"
        lines += [{"label": l_, "mb": round(mb * FRAMING, 2), "basis": "estimate"} for l_, mb in s2_strikes_estimate(ask=True) + kaggle_estimate()]
    elif what == "forces_fetch":
        title = "Fetch the forces sources"
        for sid, s_ in forces_fetch_list():
            lines.append({"label": f"{s_.get('publisher', '')}: {s_.get('title', '')} (in headless Chrome, else its archived copy)", "mb": round(float((s_.get('fetch') or {}).get('mb') or FORCES_FETCH_MB) * FRAMING, 2), "basis": "estimate"})
    elif what == "balance_un":
        title = "UN Register: " + clean(g("country"))[:60]
        lines.append({"label": f"The UN Register's file for {clean(g('country'))[:60]}: what it reported holding, by year", "mb": round((UNROCA_MB + 0.02) * FRAMING, 2), "basis": "estimate"})
    elif what == "piqbonline":
        from piquet.proseissue import issue_unread_urls  # imported when called: defined later
        from piquet.encpages import LIB_ONLINE_MAX  # imported when called: defined later
        try:
            urls = issue_unread_urls(g("id"))
        except LookupError:
            urls = []
        k = min(len(urls), LIB_ONLINE_MAX)
        title = "PIQB: read the issue's sources"
        lines.append({"label": f"{k} source page{'s' if k != 1 else ''} PIQB holds no copy of, read 20 s apart and kept" + (f" ({len(urls) - k} more next time)" if len(urls) > k else ""),
                      "mb": round(k * PIQB_PAGE_MB * FRAMING, 2), "basis": "estimate"})
    elif what == "libsend":
        from piquet.encpages import lib_estimate  # imported when called: defined later
        e = lib_estimate([t for t in g("pick").split(",") if t])
        mode = g("mode", "pdf")
        title = f"PROSE: {e['name']}"
        lines.append({"label": f"{e['pages']} pages printed here into a PDF of about {e['mb']} MB (nothing downloaded)", "mb": 0, "basis": "estimate"})
        if mode == "wormhole" or (mode == "dossier" and not e["fits_push"]):
            lines.append({"label": "The PDF uploaded to Wormhole, encrypted, for 24 hours", "mb": round(e["mb"] * 1.1, 2), "basis": "estimate"})
        elif mode == "dossier":
            lines.append({"label": "The PDF attached to each dossier's push", "mb": e["mb"], "basis": "estimate"})
    elif what == "specs":
        title = "Specs: " + clean(g("type"))[:60]
        for _w, label, mb in spec_plan(clean(g("country"))[:80], clean(g("type"))[:120], clean(g("group"))[:40]):
            lines.append({"label": label, "mb": round(mb * FRAMING, 2), "basis": "estimate"})
    elif what == "writer_crawl":
        title = "Crawl for connected stories"
        lines.append({"label": f"One GDELT search on the lead's names and places, over the last {WRITER_WEB_DAYS} days", "mb": round(SEARCH_MB * FRAMING, 2), "basis": "estimate"})
    elif what == "writer_read":
        n = max(0, min(WRITER_SRC_MAX, as_int(g("n"), 0)))
        pic = PIC_LIGHT_MB if usage_cfg().get("pic_light") else PIC_MB
        title = "Read the sources"
        lines.append({"label": f"{n} article page{'s' if n != 1 else ''} without their text yet, read once each", "mb": round(n * (ART_MB + pic) * FRAMING, 2), "basis": "estimate"})
    elif what == "trace_url":
        title = "Read the article"
        lines.append({"label": "The article's page, once, to fill in the trace", "mb": round(ART_MB * FRAMING, 2), "basis": "estimate"})
    elif what == "trace_rebase":
        t = trace_get(g("id") or b.get("id"))
        if not t:
            raise LookupError("No such trace")
        try:
            fr = trace_frame_clean(b.get("frame"))
        except ValueError:
            fr = {"mode": "preset", "days": 7}
        tmp = dict(t, covered=[], frame=fr, baseline=[], created=time.time())
        n = sum(len(x[2]) for x in trace_plan(tmp))
        title = f"Run the baseline again: {t['title']}"[:100]
        lines.append({"label": f"{n} search{'es' if n != 1 else ''} over {trace_frame_label(tmp).lower()}, then the new reports read over the next runs",
                      "mb": round((SEARCH_MB * max(1, n) + ART_MB * t["per_run"]) * FRAMING, 2), "basis": "estimate"})
    elif what == "lookup":
        title = "Search Wikidata: " + clean(g("q"))[:60]
        lines.append({"label": "One name search of Wikidata", "mb": round(WD_MB * FRAMING, 3), "basis": "estimate"})
    elif what in ("entity_search", "entity_keep"):
        e = entity_get(g("id"))
        if not e:
            raise LookupError("No such profile")
        if what == "entity_search":
            pl = entity_plan(e)
            title = "Search the news: " + e["d"]["name"][:60]
            if pl["gdelt"]:
                lines.append({"label": f"{pl['gdelt']} GDELT search{'es' if pl['gdelt'] != 1 else ''} over the part of the time frame not yet searched",
                              "mb": round(pl["gdelt"] * ENT_GDELT_MB * FRAMING, 2), "basis": "estimate"})
                lines.append({"label": f"{pl['gnews']} Bing News search{'es' if pl['gnews'] != 1 else ''}" + (" with its county and state" if pl["local"] else ""),
                              "mb": round(pl["gnews"] * ENT_GN_MB * FRAMING, 2), "basis": "estimate"})
            else:
                lines.append({"label": "The time frame is searched already: nothing to download", "mb": 0.0, "basis": "estimate"})
            if pl["waiting"]:
                lines.append({"label": f"{pl['waiting']} older window{'s' if pl['waiting'] != 1 else ''} wait for the next Refresh", "mb": 0.0, "basis": "estimate"})
        else:
            title = "Keep updated: " + e["d"]["name"][:60]
            lines.append({"label": "Nothing now; each check is one GDELT and one Bing News search", "mb": 0.0, "basis": "estimate"})
        if what == "entity_keep" or (e.get("keep") or {}).get("on"):
            month = entity_keep_mb(e) * runs_month(u["every"].get("profiles"), u) + rec_keep_mb(e)
    elif what in ("entity_own", "entity_social", "entity_find", "entity_account", "entity_un", "entity_harvest"):
        e = entity_get(g("id"))
        if not e:
            raise LookupError("No such profile")
        name, own = e["d"]["name"][:60], e.get("own") or {}
        fresh = own.get("checked") and time.time() - own["checked"] < 30 * 86400 and own.get("site") == host_of(ent_site(e) or "x://")
        if what == "entity_own":
            title = "Its own words: " + name
            if not fresh:
                lines.append({"label": "Its home page and up to two news pages, looking for feeds", "mb": round(ENT_PAGE_MB * FRAMING, 2), "basis": "estimate"})
            k = len(own.get("feeds") or []) if fresh else 2
            lines.append({"label": f"{'Its' if fresh else 'Up to'} {k} feed{'s' if k != 1 else ''}, or its news pages", "mb": round(max(1, k) * ENT_FEED_MB * FRAMING, 2), "basis": "estimate"})
        elif what == "entity_social":
            k = len(e.get("accounts") or [])
            title = "Read its accounts: " + name
            lines.append({"label": f"{k} account{'s' if k != 1 else ''}' latest posts", "mb": round(k * ENT_ACCT_MB * FRAMING, 2), "basis": "estimate"})
        elif what == "entity_find":
            title = "Find accounts: " + name
            if e.get("wikidata"):
                lines.append({"label": "The website and accounts Wikidata lists", "mb": round(ENT_WD_MB * FRAMING, 3), "basis": "estimate"})
            if ent_site(e) or e.get("wikidata"):
                lines.append({"label": "Its home page and up to two news pages, for account links and feeds", "mb": round(ENT_PAGE_MB * FRAMING, 2), "basis": "estimate"})
            lines.append({"label": "One Bluesky account search", "mb": round(ENT_BSKY_MB * FRAMING, 3), "basis": "estimate"})
        elif what == "entity_account":
            yt = re.search(r"youtube\.com/(?!channel/)", g("url"))
            title = "Add an account: " + name
            lines.append({"label": "The channel's page, to find its feed" if yt else "Its latest posts", "mb": round((ENT_YT_MB if yt else 0) + ENT_ACCT_MB * FRAMING, 2), "basis": "estimate"})
        elif what == "entity_un":
            tool = g("tool") if g("tool") in ("sherlock", "maigret") else "sherlock"
            title = f"{UN_LABEL[tool]}: {clean(g('name'))[:40]}"
            lines.append({"label": "Public profile pages on hundreds of sites, about 5 to 15 MB" if tool == "sherlock" else
                          "Public profile pages on its top 500 sites, recursive search off", "mb": UN_MB[tool], "basis": "estimate"})
        else:
            title = "theHarvester: " + (base_domain(host_of(ent_site(e))) if ent_site(e) else name)
            lines.append({"label": "Searches of certificate logs and public DNS and web indexes for its domain", "mb": UN_MB["harvester"], "basis": "estimate"})
        if what in ("entity_own", "entity_account") and (e.get("keep") or {}).get("on"):
            month = (entity_keep_mb(e) + (ENT_FEED_MB * 2 if what == "entity_own" and not fresh else ENT_ACCT_MB if what == "entity_account" else 0) * FRAMING) \
                * runs_month(u["every"].get("profiles"), u)
    elif what == "entity_records":
        e = entity_get(g("id"))
        if not e:
            raise LookupError("No such profile")
        only = g("src") if g("src") in REC_SRC else None
        title = (REC_SRC[only][0] + ": " if only else "Records: ") + e["d"]["name"][:60]
        for label, what_, mb in rec_mb(e, only):
            lines.append({"label": f"{label}: {what_}", "mb": mb, "basis": "estimate"})
        srcs = rec_sources(e)
        local = [s_["label"] for s_ in srcs if s_["on"] and s_["local"] and (not only or s_["id"] == only)]
        if local:
            lines.append({"label": f"{' and '.join(local)}: what Piquet holds", "mb": 0.0, "basis": "estimate"})
        off = [f"{s_['label']} ({s_['off']})" for s_ in srcs if not s_["on"] and not only]
        if off:
            lines.append({"label": "Off: " + "; ".join(off), "mb": 0.0, "basis": "estimate"})
        if (e.get("keep") or {}).get("on"):
            month = sum(mb for _, _, mb in rec_mb(e)) * 30 / REC_KEEP_DAYS
    elif what == "entity_background":
        e = entity_get(g("id"))
        if not e:
            raise LookupError("No such profile")
        only = g("src") if g("src") in BG_SRC else None
        title = (BG_SRC[only][0] + ": " if only else "Background: ") + e["d"]["name"][:60]
        for label, what_, mb in bg_mb(e, only):
            lines.append({"label": f"{label}: {what_}", "mb": mb, "basis": "estimate"})
        off = [f"{s_['label']} ({s_['off']})" for s_ in bg_sources(e) if not s_["on"] and not only]
        if off:
            lines.append({"label": "Off: " + "; ".join(off), "mb": 0.0, "basis": "estimate"})
    elif what == "entity_connections":
        e = entity_get(g("id"))
        if not e:
            raise LookupError("No such profile")
        title = "Connections: " + e["d"]["name"][:60]
        what_ = {"wikidata": "Who it is tied to on Wikidata, both ways", "edgar": "Officers and directors in its ownership filings",
                 "propublica": "Key employees and officers in its latest filing"}
        for s_ in conn_sources(e):
            if s_["on"]:
                lines.append({"label": f"{s_['label']}: {what_[s_['id']]}", "mb": round(CONN_SRC[s_['id']][1] * FRAMING, 3), "basis": "estimate"})
            else:
                lines.append({"label": f"Off: {s_['label']} ({s_['off']})", "mb": 0.0, "basis": "estimate"})
        lines.append({"label": "Records, the profile's own fields and your other profiles: what Piquet holds", "mb": 0.0, "basis": "estimate"})
    elif what in ("boardimg", "boardart", "boardsearch"):
        title = {"boardimg": "Add a picture from a link", "boardart": "Add an article from a link", "boardsearch": "Search the news for the board"}[what]
        lines.append({"label": {"boardimg": "The picture, up to 2.5 MB; most are far smaller", "boardart": "The article's page",
                                "boardsearch": "One GDELT search, the last three months"}[what],
                      "mb": round({"boardimg": BOARD_IMG_MB, "boardart": BOARD_ART_MB, "boardsearch": SEARCH_MB}[what] * FRAMING, 2), "basis": "estimate"})
    elif what == "keytest":
        spec = next((k for k in FREE_KEYS if k["id"] == g("id")), None)
        if not spec:
            raise LookupError("No such key")
        title = "Test " + spec["label"]
        lines.append({"label": "One small request to the service", "mb": round(0.01 * FRAMING, 3), "basis": "estimate"})
    elif what == "provinces":
        from piquet.provinces import prov_estimate, prov_theater_countries  # imported when called: defined later
        cs = prov_theater_countries() if g("theaters") else [c for c in (g("c") or "").split("|") if c]
        mb, want = prov_estimate(cs)
        title = "Province outlines"
        lines.append({"label": f"geoBoundaries' outlines of the provinces of {len(want)} {'country' if len(want) == 1 else 'countries'} not yet held"
                               + (f" ({', '.join(want[:6])}{'…' if len(want) > 6 else ''})" if want else ""), "mb": round(mb * FRAMING, 2), "basis": "estimate"})
    elif what == "acledpull":
        from piquet.acled import acled_estimate, acled_countries  # imported when called: defined later
        title = "Read ACLED now"
        lines.append({"label": f"ACLED events for the theaters' {len(acled_countries())} countries since the last read (the first read goes back 12 weeks)",
                      "mb": round(acled_estimate() * FRAMING, 2), "basis": "estimate"})
    elif what == "wayback":
        title = "Look for earlier versions in the Wayback Machine"
        lines.append({"label": "The Wayback Machine's list of copies", "mb": round(CDX_MB * FRAMING, 2), "basis": "estimate"})
        lines.append({"label": f"Up to {WAYBACK_MAX} archived copies from before Piquet first read it", "mb": round(WAYBACK_MAX * WB_MB * FRAMING, 2),
                      "basis": "estimate"})
    elif what == "pages":
        ids = [m for m in g("ids").split(",") if m in MODULES]
        title = "Turn on " + ", ".join(module_def(m)["name"] for m in ids)
        one = (3.0 + 1.0 / max(1, len(enabled_modules(p)) + len(ids))) * FRAMING
        for m in ids:
            lines.append({"label": f"First refresh of {module_def(m)['name']}", "mb": round(one, 2), "basis": "estimate"})
        month = one * len(ids) * runs_month(u["every"].get("modules"), u)
    elif what == "picks":
        k = max(1, as_int(g("n"), 1))
        label = clean(g("label")) or "your picks"
        title = f"Follow {label}"
        one = 3.0 * FRAMING
        lines.append({"label": f"{k} new pick{'s' if k != 1 else ''}: {label}", "mb": round(one * k, 2), "basis": "estimate"})
        month = one * k * runs_month(u["every"].get("modules"), u)
    elif what == "focus":
        cur = dossier(g("id")) if g("id") else None
        d = clean_dossier(b, cur)
        title = "Dossier focus" + (f": {d['name']}" if d.get("name") else "")
        mb = focus_estimate(d) if focus_on(d) else 0.0
        lines.append({"label": "A focus search, and a few articles a pick", "mb": mb, "basis": "estimate"})
        month = mb * runs_month(u["every"].get("focus"), u)
    elif what == "event":
        r = PICTURE.get("index", {}).get(g("id"))
        if g("what") == "who":
            title = "Find who else reported it"
            lines.append({"label": "One search for other outlets", "mb": round(SEARCH_MB * FRAMING, 2), "basis": "estimate"})
        else:
            k = sum(1 for m in (r or {}).get("members", []) if m.get("title_only"))
            k = min(k, CFG.get("event_fetch_max", 25))
            title = "Fetch the full reports"
            lines.append({"label": f"{k} report{'s' if k != 1 else ''}", "mb": round(k * ART_MB * FRAMING, 2), "basis": "estimate"})
    elif what == "discover":
        title = "Discover news outlets"
        lines.append({"label": "A GDELT search and a Bing News search", "mb": round(2 * SEARCH_MB * FRAMING, 2), "basis": "estimate"})
    elif what == "source":
        kind = g("kind")
        title = {"social": "Follow an account", "shows": "Follow a show", "site": "Add a source"}.get(kind, "Add a source")
        if kind == "social":
            one = 0.08
            lines.append({"label": "Its feed, read now", "mb": one, "basis": "estimate"})
            month = one * runs_month(u["every"].get("social"), u)
        elif kind == "shows":
            lines.append({"label": "Its feed, and the newest episode's transcript", "mb": 4.03, "basis": "estimate"})
            month = 0.03 * runs_month(u["every"].get("shows"), u) + 4.0 * 30
        elif kind == "channels":
            title = "News channels"
            n = max(1, as_int(g("n"), 1))
            lines.append({"label": f"{n} channel feed{'s' if n != 1 else ''}, read now", "mb": round(CHANNEL_MB * n * FRAMING, 2), "basis": "estimate"})
            month = CHANNEL_MB * n * FRAMING * runs_month(u["every"].get("shows"), u)
        else:
            one = (SEED_MB + min(u["per_site"], 25) * ART_MB) * FRAMING
            lines.append({"label": "Its section page and new articles, read now", "mb": round(one, 2), "basis": "estimate"})
            month = one * runs_month(u["every"].get("tier1"), u)
    elif what == "maplayer":
        picked = b.get("layers") or []
        title = "Add map layers" if len(picked) != 1 else "Add a map layer: " + clean(str(picked[0].get("title") or ""))[:60]
        if g("id"):
            L = next((x for x in ml_list() if x["id"] == g("id")), None)
            if not L:
                raise LookupError("No such layer")
            picked, title = [L], "Read the layer now: " + L["title"][:60]
        est = ml_estimate_mb(picked[:40])
        for x in est:
            lines.append({"label": f"{x['title'][:60]}: {(format(x['count'], ',') + (' record' if x['count'] == 1 else ' records')) if x['count'] is not None else 'its records'}, read whole",
                          "mb": x["mb"], "basis": "estimate"})
        month = sum(x["mb"] for x in est) * 30
    elif what == "kml":
        # A KML or KMZ address: its size from the server's own answer to a HEAD request, else up to the cap.
        url = g("url")
        title = "Add a KML or KMZ: " + url.rsplit("/", 1)[-1][:60]
        size = None
        try:
            if re.match(r"https?://", url) and not private_target(urlparse(url).hostname or ""):
                _, hd = logged_call(Request(url, method="HEAD", headers=dict(HEADERS)), 20, feat="app")
                size = int(hd.get("Content-Length") or 0) or None
        except Exception:
            size = None
        mb = round(size / 1e6 + .01, 2) if size else float(KML_MAX_MB)
        lines.append({"label": "The file, once now" + ("" if size else f" (its size not given; up to {KML_MAX_MB} MB)"), "mb": mb, "basis": "estimate" if not size else "measured"})
        month = mb * 30
    elif what == "retry":
        title = "Try the episode again"
        lines.append({"label": "Its audio, about 50 MB an hour, when it has no transcript", "mb": 50.0, "basis": "estimate"})
    elif what == "portrait":
        from piquet.encstory import ES_PORTRAIT_MB  # imported when called: defined later
        title = "Portrait from Wikimedia Commons"
        lines.append({"label": "Its Wikidata image, its Commons licence and the picture, once", "mb": ES_PORTRAIT_MB, "basis": "estimate"})
    elif what == "acceptance":
        from piquet.acceptance import ACC_BY_ID, acc_estimate_lines  # imported when called: defined later
        if g("pack") not in ACC_BY_ID:
            raise LookupError("No such pack")
        title = "Live checks: " + ACC_BY_ID[g("pack")]["title"]
        lines += acc_estimate_lines(g("pack"), [x for x in g("only").split(",") if x] or None)
    elif what == "update":
        step = "update" if g("step") == "update" else "check"
        title = "Install the update" if step == "update" else "Check for an update"
        lines.append({"label": "From GitHub" if step == "update" else "Ask GitHub for a new version", "mb": ASK_UPDATE_MB[step], "basis": "estimate"})
    else:
        raise ValueError("Unknown action")
    mb = round(sum(x["mb"] for x in lines), 2)
    price = u.get("price_gb") or 0
    st = budget_state(u)
    left = [x for x in (st["month_cap"] - st["month"] if st["month_cap"] else None, st["day_cap"] - st["day"] if st["day_cap"] else None)
            if x is not None]
    left_mb = round(max(0, min(left)) / 1e6, 1) if left else None
    return {"what": what, "title": title, "lines": lines, "mb": mb, "month_gb": round(month / 1000, 2),
            "price_gb": price, "cost": round(mb / 1000 * price, 2) if price else None,
            "month_cost": round(month / 1000 * price, 2) if price and month else None,
            "left_mb": left_mb, "over": left_mb is not None and mb > left_mb, "strict": st["strict"],
            "blocked": budget_blocks()}


def kinds_days(n=30):
    """Piquet's own traffic by kind for each full day logged, the newest n, today left out."""
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    kinds = kv_get("usage_kinds", {}) or {}
    return [v for k, v in sorted(kinds.items()) if k < today][-n:]


def usage_pace(n=7):
    """GB a month at the pace of the last n full days: the machine's internet traffic, and Piquet's own
    share of it. None until a full day is logged."""
    today = datetime.now(TZ).date()
    days = kv_get("usage_days", {}) or {}
    have = [days[k] for k in ((today - timedelta(days=i)).isoformat() for i in range(1, n + 1)) if k in days]
    own = kinds_days(n)
    return {"days": len(have), "gb": round(sum(have) / len(have) * 30 / 1e9, 1) if have else None,
            "own_days": len(own), "own_gb": round(sum(sum(d.values()) for d in own) / len(own) * 30 / 1e9, 1) if own else None}


# ================================================================ system: restart, stop, clean sweep

STARTED = time.time()
# Settings the reader made. A clean sweep keeps these and deletes everything else.
PRESET_KEYS = {"shows", "radio", "pulls_paused", "paused_pulls", "profile", "notify", "usage", "brief_times", "handoff_time", "update_check", "update_timer_applied", "my_sources",
               "social", "topics", "welcome_done", "dossiers", "topics_issued", "announced_commit", "pages"}


def _flush_and_exit(code, delay=1.0):
    def go():
        try:
            flush_events()
        finally:
            os._exit(code)
    threading.Timer(delay, go).start()


def system_kill():
    """Force quit: Piquet is killed at once (SIGKILL), mid-pull and all, for when it is stuck. Under systemd it is started
    again in about 10 seconds; run by hand it stays down."""
    record("system", "kill", "warn", f"{APP} force quit (button)")

    def go():
        try:
            flush_events()
        finally:
            os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))
    threading.Timer(0.5, go).start()
    return {"how": "service" if running_as_service() else "manual"}


# The Piquet launcher on the desktop and in the app menu, made once on the first run on a Linux desktop (opens it in the
# browser). Force quit is in Piquet's own header, not on the desktop. A launcher deleted is not made again.
def desktop_launchers(home=None, force=False):
    if WINDOWS or sys.platform == "darwin":
        return []
    home = home or os.path.expanduser("~")
    for d in (os.path.join(home, "Desktop"), os.path.join(home, ".local", "share", "applications")):
        try:
            os.remove(os.path.join(d, "piquet-force-quit.desktop"))     # made by the first version of this, now in the header
        except OSError:
            pass
    # The launcher opens Piquet's own window (intel.py app, which falls back to the browser): one made earlier to open
    # the browser is brought up to date where it still is; a deleted one stays deleted.
    exe_app = f'"{sys.executable}" "{ENTRY}" app'
    for d in (os.path.join(home, "Desktop"), os.path.join(home, ".local", "share", "applications")):
        f = os.path.join(d, "piquet.desktop")
        try:
            with open(f, encoding="utf-8") as fh:
                old = fh.read()
            if "xdg-open" in old:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(re.sub(r"(?m)^Exec=.*$", lambda _: "Exec=" + exe_app, old).replace("Comment=Open Piquet in the browser", "Comment=Piquet in its own window"))
        except OSError:
            pass
    if kv_get("desktop_launchers") and not force:
        return []
    desk = os.path.join(home, "Desktop")
    apps = os.path.join(home, ".local", "share", "applications")
    if not os.path.isdir(desk) and not os.path.isdir(os.path.join(home, ".config")):
        return []          # no desktop session on this machine
    icon = os.path.join(ROOT, "web", "icon-512.png")
    files = {
        "piquet.desktop": ("Piquet", "Piquet in its own window", exe_app, "Network;News;"),
    }
    made = []
    for d in (apps, desk):
        if d == desk and not os.path.isdir(desk):
            continue
        os.makedirs(d, exist_ok=True)
        for fn, (name, comment, exe, cats) in files.items():
            path = os.path.join(d, fn)
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"[Desktop Entry]\nType=Application\nName={name}\nComment={comment}\nExec={exe}\nIcon={icon}\nTerminal=false\nCategories={cats}\n")
            os.chmod(path, 0o755)
            if d == desk:
                subprocess.run(["gio", "set", path, "metadata::trusted", "true"], capture_output=True, timeout=10) if shutil.which("gio") else None
            made.append(path)
    kv_set("desktop_launchers", time.time())
    if made:
        record("system", "launchers", "info", "Piquet added to the desktop and the app menu")
    return made


def system_restart():
    """Restart the program. Under systemd it exits and systemd starts it again; run by hand it
    replaces itself with a fresh copy of the same command."""
    record("system", "restart", "info", f"{APP} restarting (button)")
    return {"how": restart_self()}


def restart_self(delay=1.0):
    """Starts Piquet again on whatever code is on disk. Under systemd or launchd it exits and is brought back;
    otherwise (run by hand, or a Windows task, which does not bring it back) it replaces itself with a fresh copy
    of the same command. Returns how."""
    if running_as_service():
        _flush_and_exit(3)
        return "service"

    def again():
        flush_events()
        cmd = [sys.executable, ENTRY, *sys.argv[1:]]
        try:
            if WINDOWS:
                # Windows has no exec that keeps the process: start a fresh one, then leave.
                subprocess.Popen(cmd, cwd=ROOT, **({"creationflags": subprocess.DETACHED_PROCESS} if started_by_service() else {}))
                os._exit(0)
            os.execv(sys.executable, cmd)
        except OSError:
            os._exit(3)
    threading.Timer(delay, again).start()
    return "exec"


def code_loads():
    """(whether the program on disk compiles, intel.py and every file in piquet/, what was wrong): checked
    before a restart onto new code."""
    try:
        r = subprocess.run([sys.executable, "-m", "py_compile", *(os.path.join(ROOT, f) for f in code_files())],
                           capture_output=True, text=True, timeout=120)
        return r.returncode == 0, (r.stderr or "").strip()[-300:]
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)[:300]


def system_stop():
    """Stop: standby. No pulls, briefs, alerts, requests or pushes until Resume, through updates
    and reboots alike. The page stays up, since Resume is pressed there."""
    os.makedirs(DATA, exist_ok=True)
    with open(STANDBY_FLAG, "w") as f:
        f.write(str(int(time.time())))
    record("system", "stop", "info", f"{APP} stopped (button): on standby until Resume")
    log("stopped: on standby until Resume")
    return {"how": "standby"}


def setup_hold():
    """First start: before anything is pulled, a fresh install (setup never finished, nothing stored)
    goes on standby until its setup ends with Start. An install already in use is left as it is."""
    if standby() or kv_get("welcome_done"):
        return False
    try:
        if db().execute("SELECT 1 FROM articles LIMIT 1").fetchone():
            return False
    except Exception:
        pass
    os.makedirs(DATA, exist_ok=True)
    with open(STANDBY_FLAG, "w") as f:
        f.write(f"setup {int(time.time())}")
    record("system", "stop", "info", f"{APP} waits for setup: nothing is pulled until Start")
    return True


def setup_start():
    """The setup's last step: setup is done and Piquet starts."""
    kv_set("welcome_done", time.time())
    kv_set("learn_seen", time.time())
    return system_resume(setup=True)


def system_resume(setup=False):
    """Resume after a stop. Briefs whose time passed while stopped are not sent late, and requests
    sent meanwhile are not answered; pulls start again on their schedule. While setup is pending
    only its Start (or the terminal's resume) starts Piquet."""
    if not standby():
        return {"resumed": False}
    if setup_pending() and not setup:
        raise ValueError("Finish setup first: Piquet starts from its last step, Start Piquet.")
    for kind, hhmm in brief_times().items():
        kv_set("sent:" + brief_id(kind, brief_slot(hhmm, datetime.now(TZ))), time.time())
    kv_set("req_since_ts", int(time.time()))
    try:
        os.remove(STANDBY_FLAG)
    except FileNotFoundError:
        pass
    record("system", "resume", "info", f"{APP} resumed (button)")
    log("resumed")
    return {"resumed": True}


def clean_sweep():
    """Delete every article, brief, report, handoff, log row, cache and the Chrome profile:
    everything stored except the settings and dossiers (the presets). Pulls resume on their own
    schedule afterwards rather than all at once, and today's briefs are not sent a second time."""
    from piquet.scheduler import TASKS  # imported when called: defined later
    before = dir_size(DATA)
    c = db()
    with c:
        for t in ("articles", "seen", "briefs", "candidates", "wire", "reports", "scbriefs", "handoffs", "events", "traces", "trace_docs",
                  "trace_versions", "incidents"):
            c.execute(f"DELETE FROM {t}")
        keys = [r[0] for r in c.execute("SELECT k FROM kv")]
        # Today's Simply Cyber mark stays, or a sweep at midday would build and send it again.
        today_sc = "sc:" + datetime.now(TZ).strftime("%Y-%m-%d")
        for k in keys:
            if k not in PRESET_KEYS and not k.startswith("migrated:") and k != today_sc:
                c.execute("DELETE FROM kv WHERE k=?", (k,))
    for kind, hhmm in brief_times().items():
        kv_set("sent:" + brief_id(kind, brief_slot(hhmm)), time.time())
    for name, _, _ in TASKS:
        kv_set("task:" + name, time.time())
    for f in os.listdir(DATA):
        if f.startswith("intel.db") or f.startswith(os.path.basename(FP_PATH)):
            continue  # fingerprints are kept until Purge fingerprints
        if f == "baselines":
            continue  # the theaters' intel baselines are kept for good (piquet/gfxpush.py)
        path = os.path.join(DATA, f)
        shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.remove(path)
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.execute("VACUUM")
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.close()
    empty = {"generated": None, "clusters": []}
    PICTURE.update(empty, **index_picture(empty))
    for k in [k for k in PICTURE if k not in ("generated", "clusters", "index", "hay", "slim")]:
        PICTURE.pop(k, None)
    CIP.clear()
    FEAT.clear()
    with TRAFFIC_LOCK:
        TRAFFIC.clear()
        TRAFFIC_FAILED.clear()
    HOST_PROFILE.clear()
    HOST_COOL.clear()
    STATE["last"] = {}
    _DISK["at"] = 0
    REG.load()
    after = dir_size(DATA)
    record("purge", "sweep", "ok", f"Clean sweep: every article, brief, report, log and cache deleted, settings and "
           f"dossiers kept. Freed {(before - after) / 1e6:.0f} MB.")
    log(f"clean sweep: freed {(before - after) / 1e6:.0f} MB")
    return {"freed": max(0, before - after), "data": after}


def dash_view():
    """What the System dashboard's tiles show beyond the rest of system_info: GDELT's last hour, encrypted DNS,
    failures in the last day and devices online. Each part on its own, so one that fails leaves the rest."""
    out, now = {}, time.time()
    try:
        from piquet.sources import GDOC_LOG, gdelt_cooling  # imported when called: defined later
        hour = [ok for t, ok in list(GDOC_LOG) if now - t < 3600]
        out["gdelt"] = {"ok": sum(hour), "refused": len(hour) - sum(hour), "cooling": int(gdelt_cooling())}
    except Exception:
        pass
    try:
        out["dns"] = securedns_view()
    except Exception:
        pass
    try:
        out["fails"] = db().execute("SELECT COALESCE(SUM(n), 0) FROM events WHERE status='fail' AND ts>=?", (now - 86400,)).fetchone()[0]
    except Exception:
        pass
    try:
        from piquet.profiles import tokens_ready  # imported when called: defined later
        T = tokens_ready()
        out["tokens"] = {"total": len(T), "on": sum(1 for t in T if t["state"] not in ("not set",)),
                         "working": sum(1 for t in T if t["state"] == "working"),
                         "issues": [t["label"] for t in T if t["state"] in ("wrong key", "no api", "expiring", "over budget")]}
    except Exception:
        pass
    try:
        from piquet.access import ONLINE, GONE_AFTER  # imported when called: defined later
        out["online"] = sum(1 for c in list(ONLINE.values()) if now - c["last"] <= GONE_AFTER)
    except Exception:
        pass
    return out


def system_info():
    from piquet.scheduler import TASKS, paused_pulls, pull_label, pulls_paused  # imported when called: defined later
    st = storage()
    n = notify_cfg()
    return {"app": APP, "version": VERSION, "build": BUILD, "pid": os.getpid(), "started": STARTED,
            "uptime": time.time() - STARTED, "service": running_as_service(), "run_by": service_label(), "svc": service_state(), "app": __import__("piquet.desktop", fromlist=["app_status"]).app_status(), "python": sys.version.split()[0],
            "platform": sys.platform, "busy": STATE["busy"], "storage": st, "disk_mb": disk_mb(),
            "month_gb": round(month_used() / 1e9, 2), "over": over_budget(), "mode": usage_mode(),
            "budget_gb": usage_cfg()["budget_gb"], "bw": bw_view(), "updates": update_view(),
            "net": {"workers": CFG.get("workers"), "per_site": CFG.get("per_site_parallel"), "slots": NET_SLOTS.cap(), "open": NET_SLOTS.used,
                    "rps": CFG.get("requests_per_second", 4), "kbps": CFG.get("max_kbps", 1000),
                    "delay": CFG.get("delay_seconds"), "timeout": CFG.get("timeout"),
                    "cooling": sorted(([h, int(t - time.time())] for h, t in HOST_COOL.items() if t > time.time()),
                                      key=lambda x: -x[1])[:20]},
            "push": push_counts(), "dossiers": len(dossiers()), "email": bool(n.get("email_on")), "dash": dash_view(), "ipr": ip_reputation(),
            "paused": pulls_paused(), "now": activity_now(), "next": activity_next()[:8],
            "tasks": [{"name": name, "label": pull_label(name), "every": every(), "last": kv_get("task:" + name),
                       "ok": kv_get("ok:" + name), "fail": kv_get("fail:" + name), "paused": name in paused_pulls()}
                      for name, every, _ in TASKS]}


def activity_now():
    """What is running this moment, for the activity panel and the System page."""
    from piquet.scheduler import paused_pulls, pull_label, pulls_paused  # imported when called: defined later
    w = PULL["wait"]
    return {"name": PULL["name"], "label": pull_label(PULL["name"]) if PULL["name"] else "", "busy": STATE["busy"],
            "since": PULL["since"], "topic": PULL["topic"], "stopping": PULL["stop"], "skipping": PULL["skip"],
            "wait": {"left": max(0, int(w["until"] - time.time())), "why": w["why"]} if w else None,
            "gdelt_cooling": int(gdelt_cooling()), "paused": pulls_paused(), "paused_pulls": sorted(paused_pulls()),
            "standby": standby()}


def activity_next():
    """The pulls in the order they come due, for Up next."""
    from piquet.scheduler import TASKS, paused_pulls, pull_label  # imported when called: defined later
    out = []
    for name, every, _ in TASKS:
        ev, last = every(), kv_get("task:" + name, 0) or 0
        at = last + ev if isinstance(ev, (int, float)) and ev else None
        out.append({"name": name, "label": pull_label(name), "every": ev, "at": at, "paused": name in paused_pulls()})
    return sorted(out, key=lambda x: (x["at"] is None, x["at"] or 0))


def activity_query(q):
    """Entries for the activity panel, newest first. after: only those newer than that id, for the live view.
    only: http (requests and Chrome pages), fail, steps (steps, waits and console lines)."""
    g = lambda k, d="": q.get(k, [d])[0]
    after, only, words = as_int(g("after"), 0) or 0, g("only"), g("q").lower().strip()
    limit = min(1000, as_int(g("limit"), 300) or 300)
    with TRAFFIC_LOCK:
        rows = sorted([*TRAFFIC, *TRAFFIC_FAILED], key=lambda x: -x["id"])
    out = []
    for e in rows:
        if e["id"] <= after:
            break
        k = e.get("kind")
        if only == "http" and k not in ("http", "chrome") or only == "fail" and not traffic_failed(e) \
                or only == "steps" and k not in ("step", "wait", "log", "stop"):
            continue
        if words and words not in " ".join(str(e.get(x, "")) for x in ("url", "final", "err", "text", "during")).lower():
            continue
        out.append({x: e.get(x) for x in ("id", "t", "kind", "method", "url", "status", "ok", "ms", "bytes", "err",
                                           "text", "during", "fail", "body", "truncated")})
        if len(out) >= limit:
            break
    return {"now": activity_now(), "items": out, "last": rows[0]["id"] if rows else 0, "next": activity_next()[:8],
            "kept": {"all": TRAFFIC_CFG["keep"], "failed": TRAFFIC_CFG["keep_failed"]}}


def activity_body(e):
    """The reply as text: unzipped, decoded by its charset, and laid out if it is JSON."""
    try:
        with open(os.path.join(TRAFFIC_DIR, f"{e['id']}.gz"), "rb") as f:
            raw = gzip.decompress(f.read())
    except OSError:
        return None, ""
    enc = (e.get("enc") or "").lower()
    try:
        # A stream decoder, since a reply read only in part (or cut at the size limit) is a gzip without its end.
        if enc == "gzip":
            raw = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw)
        elif enc == "deflate":
            raw = zlib.decompressobj(zlib.MAX_WBITS if raw[:1] == b"x" else -zlib.MAX_WBITS).decompress(raw)
    except zlib.error:
        pass  # shown as it came
    m = re.search(r"charset=([\w-]+)", e.get("ctype") or "")
    try:
        text = raw.decode(m.group(1) if m else "utf-8", "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    if text.lstrip()[:1] in "{[" and len(text) < 2_000_000:
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except ValueError:
            pass
    return raw, text


# ================================================================ code map
# What each part of the program does, read from its files so it never goes stale: each section under a
# "# ====" header in intel.py or piquet/ with its file and the lines it spans, the comment that opens it, its functions, the sites it reaches, the
# settings it reads and what it sends. `python3 intel.py codemap` writes it to docs/CODEMAP.md; the app shows it live.
CODE_HEAD = re.compile(r"^# =+ (.+)$")
CODE_SITE = re.compile(r"""["'](?:https?:)?//([a-z0-9.-]+\.[a-z]{2,})""", re.I)
CODE_SETTING = re.compile(r"""\b(?:CFG(?:\.get\(|\[)|kv_get\()["']([\w.:-]+)["']""")
CODE_SENDS = {"pushes to phones (ntfy)": re.compile(r"\bsend_push\(|\bdeliver\(|\bntfy_send|NTFY \+"), "email": re.compile(r"\bsend_email\(|smtplib"),
              "posts to linked accounts": re.compile(r"\bpost_to_account|\baccount_post|statuses|sendMessage|webhooks"),
              "Chrome page loads": re.compile(r"\bchrome_page\(|\bbrowser_bin\(\)"), "web requests": re.compile(r"\bfetch\(|\bfetch_bytes\(|\bopen_url\(|OPENER\.open")}


def code_map():
    """[{name, file, start, end, about, functions, sites, settings, sends}] for every section: the piquet
    package's files in the order intel.py imports them, then intel.py."""
    with open(os.path.join(ROOT, "intel.py"), encoding="utf-8") as f:
        seen = re.findall(r"^from piquet\.(\w+) import \*", f.read(), re.M)
    files = code_files()[1:]
    files.sort(key=lambda fn: seen.index(fn[7:-3]) if fn[7:-3] in seen else len(seen))
    out = []
    for fn in files + ["intel.py"]:
        out += code_map_file(fn)
    return out


def code_map_file(fn):
    """The sections of one file of the program, fn relative to ROOT."""
    with open(os.path.join(ROOT, fn), encoding="utf-8") as f:
        lines = f.read().split("\n")
    heads = [(i, m.group(1).strip()) for i, ln in enumerate(lines) if (m := CODE_HEAD.match(ln))]
    out = []
    for n, (i, name) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        body = lines[i + 1:end]
        about = []
        for ln in body:
            if not ln.startswith("#"):
                break
            about.append(ln.lstrip("# ").rstrip())
        text = "\n".join(body)
        sites = sorted({h.lower().removeprefix("www.") for h in CODE_SITE.findall(text) if not h.lower().endswith(("example.com", "example", "localhost"))})
        out.append({"name": name, "file": fn, "start": i + 1, "end": end, "about": " ".join(about).strip(),
                    "functions": [m.group(1) for ln in body if (m := re.match(r"(?:async )?def (\w+)\(", ln))],
                    "sites": sites[:20], "settings": sorted(set(CODE_SETTING.findall(text)))[:30],
                    "sends": [k for k, rx in CODE_SENDS.items() if rx.search(text)]})
    return out


def code_map_md():
    """The code map as docs/CODEMAP.md."""
    L = [f"# {APP} code map", "", f"Made by `python3 intel.py codemap` from the code itself ({VERSION['commit']}). Each section is a `# ====` header in intel.py or a file in piquet/.", ""]
    for x in code_map():
        L += [f"## {x['name']}", "", f"`{x['file']}`, lines {x['start']}–{x['end']}." + (f" {x['about']}" if x["about"] else ""), ""]
        if x["sends"]:
            L.append(f"- **Sends:** {', '.join(x['sends'])}")
        if x["sites"]:
            L.append(f"- **Sites:** {', '.join(x['sites'])}")
        if x["settings"]:
            L.append(f"- **Settings:** {', '.join('`' + k + '`' for k in x['settings'])}")
        if x["functions"]:
            L.append(f"- **Functions ({len(x['functions'])}):** {', '.join('`' + k + '`' for k in x['functions'][:40])}{' …' if len(x['functions']) > 40 else ''}")
        L.append("")
    return "\n".join(L)


# ================================================================ test runs
# A test from the Log page: the reader picks the button to try (every button in the program, read from its pages'
# code and grouped by page), starts, presses it, and ends with how it went. Everything that happened in between is
# kept with the test: what the reader pressed and saw (each button, each toast, each request the page made and its
# answer, each page error, sent from the page), and Piquet's own log, console lines and network requests of the
# window. Kept TEST_KEEP tests, apart from the log's 14 days. The log notes each test with a link to its results.
# Test mode (the Tests page) is a test of everything: on until the reader turns it off, every click and every request
# kept, with the Piquet functions each request ran.
TEST = {"cur": None, "lock": threading.Lock(), "srv": []}
TEST_KEEP = 60
TEST_MAX_SECS = 3600       # a test left running ends itself after an hour
TEST_MODE_MAX_SECS = 12 * 3600   # test mode, after twelve
TEST_SRV_MAX = 20000
# ================================================================ request timings
# How long each page request takes on this Piquet, kept so the slow ones can be found and sped up (Log page,
# Slowest requests). One row a path (with a map's src, since each map is built on its own): how many, the average,
# the slowest with its query, the last, and how many took a second or more. Saved every few minutes so a restart
# keeps them; Clear starts again.
REQ_TIMES = {}
REQ_LOCK = threading.Lock()
REQ_SKIP = re.compile(r"^/api/(status|here|activity|timings)\b")   # the page's own polls, and this list
REQ_SAVE_EVERY = 300
REQ_ROWS_MAX = 400
_REQ_SAVED = [0.0]


def req_key(path, query=""):
    """The row a request counts in: its path, and for a map its src and kind."""
    from urllib.parse import parse_qs
    q = parse_qs(query or "")
    extra = [f"{k}={q[k][0]}" for k in ("src", "kind") if k in q and ("map" in path or path.endswith(("/balance", "/track")))]
    return path + (" " + " ".join(extra) if extra else "")


def _req_saved_rows():
    """The saved table. It once shared the phone limiter's "req_times" key (a list of stamps), so only a dict of rows counts."""
    d = kv_get("req_timings")
    return {k: r for k, r in d.items() if isinstance(r, dict) and r.get("n")} if isinstance(d, dict) else {}


def req_note(path, query, ms, code=200):
    """One request done: counted against its row."""
    if not path.startswith("/api/") or REQ_SKIP.match(path):
        return
    k, now = req_key(path, query), time.time()
    with REQ_LOCK:
        if not REQ_TIMES and not _REQ_SAVED[0]:
            REQ_TIMES.update(_req_saved_rows())
            _REQ_SAVED[0] = now
        r = REQ_TIMES.get(k)
        if r is None:
            if len(REQ_TIMES) >= REQ_ROWS_MAX:
                return
            r = REQ_TIMES[k] = {"n": 0, "total": 0, "max": 0, "max_q": "", "max_at": 0, "last": 0, "at": 0, "slow": 0, "fail": 0}
        r["n"] += 1
        r["total"] += ms
        r["last"], r["at"] = ms, now
        if ms >= 1000:
            r["slow"] += 1
        if code >= 500:
            r["fail"] += 1
        if ms >= r["max"]:
            r["max"], r["max_q"], r["max_at"] = ms, (query or "")[:200], now
        due = now - _REQ_SAVED[0] >= REQ_SAVE_EVERY
        if due:
            _REQ_SAVED[0] = now
            snap = json.loads(json.dumps(REQ_TIMES))
    if due:
        kv_set("req_timings", snap)


def req_times():
    """The rows, slowest average first, with when counting began."""
    with REQ_LOCK:
        if not REQ_TIMES and not _REQ_SAVED[0]:
            REQ_TIMES.update(_req_saved_rows())
            _REQ_SAVED[0] = time.time()
        rows = [dict(r, key=k, avg=round(r["total"] / r["n"]) if r["n"] else 0) for k, r in REQ_TIMES.items()]
    rows.sort(key=lambda r: (-r["avg"], -r["max"]))
    return {"since": (kv_get("req_times_since") or 0) or (min((r["at"] for r in rows), default=0)), "rows": rows}


def req_times_clear():
    with REQ_LOCK:
        REQ_TIMES.clear()
        _REQ_SAVED[0] = time.time()
    kv_set("req_timings", {})
    kv_set("req_times_since", time.time())
    return req_times()


# Requests left out of a test so they do not bury it: the test's own, and the page's status and presence polls.
TEST_QUIET = re.compile(r"^/api/(test|tests|checks|status|here)\b")
TEST_ROWS_MAX = 20000
TEST_PAGES = {"index.html": "", "app.js": "Everywhere", "brief.js": "HUB and feeds", "feeds.js": "HUB and feeds", "cip.js": "CIP",
              "warroom.js": "War Room and Commands", "signals.js": "War Room and Commands", "editions.js": "Handoffs", "pages.js": "Your pages",
              "log.js": "Log", "tests.js": "Tests", "settings.js": "Settings", "bots.js": "Settings", "controls.js": "System", "dossiers.js": "Dossiers", "traces.js": "Traces and profiles",
              "fingerprints.js": "Traces and profiles", "tour.js": "Tour", "editorial.js": "Editorial", "report.js": "Reports",
              "writer.js": "Writer", "popouts.js": "Pop-outs", "counts.js": "War Room and Commands", "board.js": "Cork board", "maps.js": "Maps", "graphics.js": "Graphics", "library.js": "PROSE", "sleep.js": "Everywhere", "turnover.js": "Everywhere"}
TEST_VIEWS = {"overview": "HUB and feeds", "cip": "CIP", "war": "War Room and Commands", "commands": "War Room and Commands",
              "groups": "Groups", "handoffs": "Handoffs", "traces": "Traces and profiles", "mod": "Your pages", "social": "Social", "shows": "Shows",
              "radio": "Radio", "wire": "The Wire", "sources": "Sources", "log": "Log", "tests": "Tests", "dossiers": "Dossiers", "pubs": "Editorial",
              "system": "System", "settings": "Settings"}
TEST_HASH = {"HUB and feeds": "#overview", "CIP": "#cip", "War Room and Commands": "#war", "Groups": "#groups",
             "Handoffs": "#handoffs", "Traces and profiles": "#traces", "Social": "#social", "Shows": "#shows", "Radio": "#radio",
             "The Wire": "#wire", "Sources": "#sources", "Log": "#log", "Tests": "#tests", "Dossiers": "#dossiers", "Editorial": "#pubs", "System": "#system",
             "Settings": "#settings", "Writer": "#pubs", "Reports": "#traces", "Cork board": "#traces"}
_TEST_BTN = {"sig": None, "rows": []}


def test_label(raw):
    """A button's words as the page shows them: a ${...} part becomes its longest quoted words (a label that changes
    while something runs is listed by its usual words), tags and icons dropped."""
    def lit(m):
        q = [x for x in re.findall(r'"([^"$<>{}]{2,60})"', m.group(0)) if re.search(r"[A-Za-z]{2}", x)]
        return max(q, key=len) if q else ""
    t = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", lit, raw)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"\s+", " ", t).strip(" ·–-")
    return t if 3 <= len(t) <= 60 and re.match(r"[A-Za-z0-9‹›+−⟲]", t) and re.search(r"[A-Za-z]{2}", t) and not re.search(r"[{}$=?\"`;:]$|[{}$=?\"`;]", t) else ""


def test_buttons():
    """Every button in the program: [{page, label, hash}] from web/index.html (by the page each sits in) and each
    script (by the page it draws), once each, read again when the code changes."""
    sig = BUILD
    if _TEST_BTN["sig"] == sig:
        return _TEST_BTN["rows"]
    seen, rows = set(), []
    for fn in web_files():
        base = os.path.basename(fn)
        if not base.endswith((".html", ".js")):
            continue
        try:
            with open(os.path.join(ROOT, fn), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        views = [(m.start(), TEST_VIEWS.get(m.group(1), "")) for m in re.finditer(r'<section class="view[^"]*" id="v-(\w+)"', text)] if base == "index.html" else []
        for m in re.finditer(r"<button\b[^>]*>(.*?)</button>", text, re.S):
            lab = test_label(m.group(1))
            if not lab:
                continue
            page = TEST_PAGES.get(base, "Everywhere")
            if base == "index.html":
                page = next((v for at, v in reversed(views) if at < m.start()), "") or "Everywhere"
            if (page, lab.lower()) in seen:
                continue
            seen.add((page, lab.lower()))
            rows.append({"page": page, "label": lab, "hash": TEST_HASH.get(page, "")})
    rows.sort(key=lambda r: (r["page"] != "Everywhere", r["page"], r["label"].lower()))
    _TEST_BTN.update(sig=sig, rows=rows)
    return rows


_TEST_FNS = {"sig": None, "map": {}}


def test_functions():
    """Every function the page's scripts declare at their top level, {name: file}: what test mode follows."""
    if _TEST_FNS["sig"] == BUILD:
        return _TEST_FNS["map"]
    out = {}
    for fn in web_files():
        if not fn.endswith(".js"):
            continue
        try:
            with open(os.path.join(ROOT, fn), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        for m in re.finditer(r"^(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)", text, re.M):
            out.setdefault(m.group(1), os.path.basename(fn))
    _TEST_FNS.update(sig=BUILD, map=out)
    return out


def test_db():
    c = db()
    c.execute("CREATE TABLE IF NOT EXISTS test_rows(test TEXT, t REAL, src TEXT, kind TEXT, status TEXT, text TEXT, detail TEXT)")
    c.execute("CREATE INDEX IF NOT EXISTS test_rows_test ON test_rows(test, t)")
    return c


def tests_all():
    return kv_get("tests") or []


def test_current():
    with TEST["lock"]:
        cur = TEST["cur"]
    if cur and time.time() - cur["start"] > (TEST_MODE_MAX_SECS if cur.get("mode") else TEST_MAX_SECS):
        test_end(cur["id"], "", "Ended by itself after twelve hours." if cur.get("mode") else "Ended by itself after an hour.")
        return None
    return cur


def test_on():
    """True while a test or test mode runs (read on every request, so no lock and no clock)."""
    return TEST["cur"] is not None


# Code run during a test: each request's Piquet functions, counted by sys.setprofile on the request's own thread.
_TEST_CODE = {}


def _test_where(code):
    w = _TEST_CODE.get(code)
    if w is None:
        f = code.co_filename
        w = ""
        if f.startswith(ROOT):
            rel = os.path.relpath(f, ROOT).replace(os.sep, "/")
            if rel.startswith("piquet/") or rel == "intel.py":
                w = f"{code.co_name} ({rel.split('/')[-1]}:{code.co_firstlineno})"
        _TEST_CODE[code] = w
    return w


def test_trace_begin():
    """Start counting the Piquet functions this thread runs. Returns the counter, or None when no test runs."""
    if not test_on():
        return None
    calls = {"n": 0, "seen": {}}

    def prof(frame, event, arg):
        if event != "call":
            return
        w = _test_where(frame.f_code)
        if w:
            calls["n"] += 1
            calls["seen"][w] = calls["seen"].get(w, 0) + 1
            if calls["n"] > 300000:
                sys.setprofile(None)
    sys.setprofile(prof)
    return calls


def test_trace_end(calls, method, path, code, ms, err=""):
    """Stop counting and keep the request with the test: what it was, how it answered, the functions it ran."""
    sys.setprofile(None)
    cur = TEST["cur"]
    if calls is None or not cur or TEST_QUIET.match(path):
        return
    seen = calls["seen"]
    fns = ", ".join(f"{k} x{v}" if v > 1 else k for k, v in list(seen.items())[:200])
    detail = " · ".join(x for x in (f"status {code}" if code else "", f"{ms} ms", f"{len(seen)} Piquet functions, {calls['n']:,} calls") if x)
    detail += (f"\nRan, in the order first called: {fns}" if fns else "") + (f"\n\n{err}" if err else "")
    st = "fail" if err or (code or 0) >= 500 else "warn" if (code or 0) >= 400 and code != 401 else "ok"
    with TEST["lock"]:
        if len(TEST["srv"]) < TEST_SRV_MAX:
            TEST["srv"].append((cur["id"], time.time(), "server", "request", st, f"{method} {path}", detail[:8000]))


def _test_srv_flush():
    with TEST["lock"]:
        rows, TEST["srv"] = TEST["srv"], []
    if rows:
        c = test_db()
        with c:
            c.executemany("INSERT INTO test_rows VALUES(?,?,?,?,?,?,?)", rows)


def test_start(b, who=""):
    """Start a test of one button, or test mode (b["mode"]): everything until it is turned off. One at a time."""
    if test_current():
        raise ValueError("A test is already running. End it first.")
    mode = bool(b.get("mode"))
    label = "Test mode" if mode else str(b.get("label") or "").strip()[:80]
    if not label:
        raise ValueError("Pick what to test.")
    t = {"id": "t" + secrets.token_hex(5), "label": label, "page": "" if mode else str(b.get("page") or "")[:60], "note": str(b.get("note") or "").strip()[:500],
         "start": time.time(), "end": None, "outcome": "", "by": str(who or "")[:80], "n": 0, "mode": mode}
    with TEST["lock"]:
        TEST["srv"] = []
        TEST["cur"] = t
    flush_events()
    record("test", label, "info", f"Test started: {label}" + (f" ({t['page']})" if t["page"] else ""), test=t["id"])
    return t


def test_client(tid, rows):
    """What the page saw during the test: buttons pressed, toasts, its requests and their answers, page errors."""
    cur = test_current()
    if not cur or cur["id"] != tid:
        raise LookupError("That test is not running.")
    keep = []
    for r in (rows if isinstance(rows, list) else [])[:400]:
        if not isinstance(r, dict):
            continue
        kind = str(r.get("kind") or "")[:20]
        if kind not in ("click", "toast", "api", "error", "page", "note", "input", "code", "key"):
            continue
        t = float(r.get("t") or time.time())
        keep.append((tid, t if cur["start"] - 5 <= t <= time.time() + 5 else time.time(), "code" if kind == "code" else "page", kind,
                     str(r.get("status") or "info")[:8], str(r.get("text") or "")[:600], str(r.get("detail") or "")[:4000]))
    c = test_db()
    with c:
        c.executemany("INSERT INTO test_rows VALUES(?,?,?,?,?,?,?)", keep)
    return {"kept": len(keep)}


def test_end(tid, outcome="", note=""):
    """End the test: copy Piquet's log, console lines and network requests of its window into it, and note it in the log."""
    with TEST["lock"]:
        cur = TEST["cur"]
        if not cur or cur["id"] != tid:
            raise LookupError("That test is not running.")
        TEST["cur"] = None
    end = time.time()
    _test_srv_flush()
    flush_events()
    net_flush()
    c = test_db()
    ev = c.execute("SELECT ts, kind, name, status, summary, detail, n FROM events WHERE ts BETWEEN ? AND ? AND NOT (kind='test' AND name=?) ORDER BY ts",
                   (cur["start"], end + 1, cur["label"])).fetchall()
    rows = [(tid, ts, "console" if kind == "console" else "log", kind, st, (f"{name}: " if kind != "console" else "") + summ + (f" (x{n_})" if n_ and n_ > 1 else ""), det or "")
            for ts, kind, name, st, summ, det, n_ in ev]
    nl = c.execute("SELECT t, feat, site, method, status, ok, down, up, url, fields, err FROM netlog WHERE t BETWEEN ? AND ? ORDER BY t", (cur["start"], end + 1)).fetchall()
    rows += [(tid, t, "network", feat or "", "ok" if ok else "fail", f"{method} {url}", " · ".join(x for x in (
        f"status {status}" if status else "", f"{down:,} bytes in" if down else "", f"{up:,} bytes out" if up else "",
        f"fields: {fields}" if fields else "", f"error: {err}" if err else "", f"feature: {feat}" if feat else "") if x))
        for t, feat, site, method, status, ok, down, up, url, fields, err in nl]
    with c:
        c.executemany("INSERT INTO test_rows VALUES(?,?,?,?,?,?,?)", rows[:TEST_ROWS_MAX])
    n_all = c.execute("SELECT COUNT(*) FROM test_rows WHERE test=?", (tid,)).fetchone()[0]
    fails = c.execute("SELECT COUNT(*) FROM test_rows WHERE test=? AND status='fail'", (tid,)).fetchone()[0]
    cur.update(end=end, outcome=outcome if outcome in ("worked", "failed") else "", n=n_all, fails=fails,
               note=(cur["note"] + ("\n" if cur["note"] and note else "") + str(note or "").strip())[:1000])
    keep = [cur] + [x for x in tests_all() if x["id"] != tid]
    gone = [x["id"] for x in keep[TEST_KEEP:]]
    kv_set("tests", keep[:TEST_KEEP])
    if gone:
        with c:
            c.executemany("DELETE FROM test_rows WHERE test=?", [(g_,) for g_ in gone])
    st = "fail" if cur["outcome"] == "failed" else "ok" if cur["outcome"] == "worked" else "info"
    record("test", cur["label"], st, f"Test: {cur['label']}" + {"worked": ", worked", "failed": ", did not work"}.get(cur["outcome"], "")
           + f". {n_all} entries, {fails} failed", test=tid)
    return cur


def test_mark(tid, outcome="", note=None):
    """Say how a finished test went (test mode ends without asking), or change it."""
    keep = tests_all()
    t = next((x for x in keep if x["id"] == tid), None)
    if not t:
        raise LookupError("No such test.")
    t["outcome"] = outcome if outcome in ("worked", "failed") else ""
    if note is not None:
        t["note"] = str(note).strip()[:1000]
    kv_set("tests", keep)
    return t


def test_get(tid):
    t = next((x for x in tests_all() if x["id"] == tid), None)
    cur = test_current()
    if cur and cur["id"] == tid:
        _test_srv_flush()
    if not t and cur and cur["id"] == tid:
        t = cur
    if not t:
        raise LookupError("No such test.")
    rows = test_db().execute("SELECT t, src, kind, status, text, detail FROM test_rows WHERE test=? ORDER BY t", (tid,)).fetchall()
    return {**t, "running": bool(cur and cur["id"] == tid),
            "rows": [{"t": a, "src": b_, "kind": k, "status": s_, "text": x, "detail": d} for a, b_, k, s_, x, d in rows]}


def test_delete(tid):
    kv_set("tests", [x for x in tests_all() if x["id"] != tid])
    c = test_db()
    with c:
        c.execute("DELETE FROM test_rows WHERE test=?", (tid,))
    return {"ok": True}


# ================================================================ program checks
# Piquet's own checks (tests/), run from the Tests page: in a process of their own at low priority, each from a
# temporary copy of the program, so they never touch this copy's data and send nothing to the network. Each check's
# result is written as it finishes, so the page shows how far it has got. The last CHECKS_KEEP runs are kept.
CHECKS = {"run": None, "proc": None, "lock": threading.Lock()}
CHECKS_KEEP = 20
CHECKS_DIR = os.path.join(DATA, "checks")
_CHECKS_CODE = r"""
import json, sys, time, unittest
out = open(sys.argv[1], "a", buffering=1, encoding="utf-8")
w = lambda **k: out.write(json.dumps(k) + "\n")
class R(unittest.TestResult):
    def startTest(self, t):
        super().startTest(t); self.t0 = time.time()
    def _w(self, t, st, err=""):
        w(id=t.id(), st=st, ms=int((time.time() - getattr(self, "t0", time.time())) * 1000), err=err[:12000])
    def addSuccess(self, t): super().addSuccess(t); self._w(t, "ok")
    def addFailure(self, t, e): super().addFailure(t, e); self._w(t, "fail", self._exc_info_to_string(e, t))
    def addError(self, t, e): super().addError(t, e); self._w(t, "error", self._exc_info_to_string(e, t))
    def addSkip(self, t, why): super().addSkip(t, why); self._w(t, "skip", str(why))
    def addExpectedFailure(self, t, e): super().addExpectedFailure(t, e); self._w(t, "ok")
    def addUnexpectedSuccess(self, t): super().addUnexpectedSuccess(t); self._w(t, "fail", "Passed, but was expected to fail.")
    def addSubTest(self, t, sub, e):
        super().addSubTest(t, sub, e)
        if e is not None:
            self._w(sub, "fail" if issubclass(e[0], t.failureException) else "error", self._exc_info_to_string(e, t))
suite = unittest.defaultTestLoader.discover("tests")
w(total=suite.countTestCases())
suite.run(R())
w(done=True)
"""


def _checks_index():
    return kv_get("checks") or []


def _checks_read(path):
    total, rows, done = 0, [], False
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if "total" in r:
                    total = r["total"]
                elif r.get("done"):
                    done = True
                elif "id" in r:
                    rows.append(r)
    except OSError:
        pass
    return total, rows, done


def _checks_count(rows):
    c = {"ok": 0, "fail": 0, "error": 0, "skip": 0}
    for r in rows:
        c[r["st"]] = c.get(r["st"], 0) + 1
    return c


def checks_state():
    """The run going now with how far it has got, and the runs kept."""
    with CHECKS["lock"]:
        run = dict(CHECKS["run"]) if CHECKS["run"] else None
    if run:
        total, rows, _ = _checks_read(run["file"])
        run.update(total=total, done=len(rows), counts=_checks_count(rows))
        run.pop("file", None)
    return {"run": run, "runs": _checks_index()}


def checks_start(who=""):
    """Run Piquet's checks. One run at a time."""
    with CHECKS["lock"]:
        if CHECKS["run"]:
            raise ValueError("The checks are already running.")
        if not os.path.isdir(os.path.join(ROOT, "tests")):
            raise ValueError("This copy of Piquet has no tests folder.")
        os.makedirs(CHECKS_DIR, exist_ok=True)
        rid = "c" + time.strftime("%Y%m%d-%H%M%S") + secrets.token_hex(2)
        path = os.path.join(CHECKS_DIR, rid + ".jsonl")
        env = {k: v for k, v in os.environ.items() if k != "PIQUET_SERVICE"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        low = (lambda: os.nice(15)) if not WINDOWS else None
        errf = open(os.path.join(CHECKS_DIR, rid + ".out"), "wb")
        p = subprocess.Popen([sys.executable, "-c", _CHECKS_CODE, path], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                             stdout=errf, stderr=subprocess.STDOUT, preexec_fn=low, **NEW_GROUP)
        errf.close()
        run = {"id": rid, "start": time.time(), "by": str(who or "")[:80], "commit": VERSION.get("commit", ""), "file": path}
        CHECKS.update(run=run, proc=p)
    record("test", "Piquet's checks", "info", "Checks started")
    threading.Thread(target=_checks_wait, args=(p, run), daemon=True, name="checks").start()
    return checks_state()


def checks_stop():
    with CHECKS["lock"]:
        p, run = CHECKS["proc"], CHECKS["run"]
        if run:
            run["stopped"] = True
    if p:
        kill_tree(p)
    return {"ok": True}


def _checks_wait(p, run):
    try:
        p.wait()
    except Exception:
        pass
    total, rows, done = _checks_read(run["file"])
    cnt = _checks_count(rows)
    out = ""
    try:
        with open(run["file"][:-6] + ".out", "rb") as f:
            out = f.read()[-6000:].decode("utf-8", "replace")
    except OSError:
        pass
    how = "stopped" if run.get("stopped") else "done" if done else "broke"
    end = time.time()
    summ = {"id": run["id"], "start": run["start"], "end": end, "by": run["by"], "commit": run["commit"], "total": total,
            "ran": len(rows), "counts": cnt, "how": how, "code": p.returncode}
    try:
        with open(os.path.join(CHECKS_DIR, run["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(dict(summ, rows=rows, out=out if how != "done" or cnt["fail"] or cnt["error"] else ""), f)
        for ext in (".jsonl", ".out"):
            os.remove(run["file"][:-6] + ext)
    except OSError:
        pass
    keep = [summ] + _checks_index()
    for gone in keep[CHECKS_KEEP:]:
        try:
            os.remove(os.path.join(CHECKS_DIR, gone["id"] + ".json"))
        except OSError:
            pass
    kv_set("checks", keep[:CHECKS_KEEP])
    with CHECKS["lock"]:
        CHECKS.update(run=None, proc=None)
    bad = cnt["fail"] + cnt["error"]
    record("test", "Piquet's checks", "fail" if bad or how == "broke" else "info" if how == "stopped" else "ok",
           f"Checks {'stopped' if how == 'stopped' else 'could not finish' if how == 'broke' else 'done'}: {cnt['ok']} passed, {bad} failed, "
           f"{cnt['skip']} skipped of {total}, in {int(end - run['start']) // 60} min {int(end - run['start']) % 60} s")


def checks_get(rid):
    if not re.fullmatch(r"c[\w-]{1,40}", rid or ""):
        raise LookupError("No such run.")
    try:
        with open(os.path.join(CHECKS_DIR, rid + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        raise LookupError("That run is no longer kept.")


def checks_delete(rid):
    kv_set("checks", [x for x in _checks_index() if x["id"] != rid])
    if re.fullmatch(r"c[\w-]{1,40}", rid or ""):
        try:
            os.remove(os.path.join(CHECKS_DIR, rid + ".json"))
        except OSError:
            pass
    return {"ok": True}


# ==== hand-kept files
# The files copied by hand from published sources: what each holds, which pages read it, how often it should be looked
# at again, and what the 2026-11-22 audit found. The Tests page lists them, each with the newest date it was checked
# or copied (its own "checked" and "copied" fields) and whether a review is due. Nothing here is downloaded.
HAND_FILES = (
    ("forces.json", "Armed forces personnel, ranked by source", "Counts, Balance, map cards, PROSE", 30,
     "China, Taiwan, Japan and Russia. New editions are looked for monthly. Each figure is checked against its quoted words (Tests page, Evidence store)."),
    ("holdings.json", "Equipment and personnel tables (IISS figures as published)", "Counts, Balance, PROSE", 90,
     "China's and Taiwan's tables are the 2022 and 2023 editions (IISS via TIME, and a 2023 report), shown flagged as old (user, 27 November 2026); only Poland's (2025 edition) is current. Personnel here is superseded by forces.json. Each figure is recorded with its table row (Tests page, Evidence store)."),
    ("deliveries.json", "Orders and deliveries by programme", "Balance, Counts", 90, "Each source carries the day it was last read and copied in (17 November 2026, from the file's history); each shipment its own source, date and words, checked against them (Tests page, Evidence store)."),
    ("transfers.json", "Arms transfers reported to the OSCE", "Balance", 365, "Filed once a year; add the new year's filing when it is out."),
    ("nato.json", "NATO's defence expenditure tables", "Balance, Counts", 365, "NATO's yearly report; copy the new tables when it comes out (usually June)."),
    ("purl.json", "PURL contributions to Ukraine", "Graphics, Balance", 30, "Total as of 23 July 2026 ($6.7 billion, 29 countries); no newer official total found on 22 November 2026."),
    ("dow-afr.json", "The Department of War's Agency Financial Report", "Counts (United States)", 365, ""),
    ("dow-budget.json", "The Department of War's budget books", "Counts (United States)", 365, ""),
    ("official-reports.json", "Official assessments (USCC) by theater", "War Room, Commands", 90, ""),
    ("costs.json", "Unit prices for war costs", "Balance, Costs layer", 180,
     "74 of 77 prices are estimates, each with its basis. Every price is shown in 2025 dollars (deflators.json), the price as given kept beside it."),
    ("deflators.json", "Price indexes: BLS CPI-U and the DoD deflators (Green Book FY 2027)", "War costs (Balance, Costs layer)", 365,
     "CPI-U annual averages from BLS (2025 as published, October not collected); DoD Procurement and total deflators from the FY 2027 Green Book, Table 5-4 (archived copy of 14 November 2026). Add a year when BLS publishes it (January) and the next Green Book's table when it is out."),
    ("deployment-counts.json", "Official deployment counts and crew sizes", "War Room, Commands, maps", 30,
     "Official counts are CRS, NATO and the Polish and Canadian defence ministries, checked 12-23 November 2026. Crew sizes are each class's maximum from the Navy's fact files (archived copies), checked 22 November 2026. Each figure is checked against its quoted words (Tests page, Evidence store)."),
    ("deployments.json", "What the deployment map looks for: groups, carriers, places, actors, UN missions", "War Room, Commands, maps", 180,
     "Names and places, not counts; no checked dates kept."),
    ("presence.json", "U.S. presence with no current count", "Commands (app and PROSE posture)", 90, "Kuwait, Jordan and Bahrain, each with its CRS source; no official current rotational count is published for CENTCOM. Djibouti taken out on 27 November 2026: CRS's count at Camp Lemonnier (deployment-counts.json) covers it."),
    ("agencies.json", "U.S. agencies' offices abroad", "Map country cards", 30, "USSS and part of HSI by hand; DEA, FBI, State, NCIS and Peace Corps read monthly from archive copies (kept under data/evidence/agencies). Both lists are recorded together (Tests page, Evidence store)."),
    ("elections.json", "Seats not up in each general election (AP)", "Politics, Traces", 365, "The 3 November 2026 election's seats; no checked date kept. Add the next cycle's before it."),
    ("commands.json", "Combatant commands: areas, headquarters, feeds", "Commands", 365, "Areas as the Unified Command Plan map draws them; no checked date kept."),
    ("calendar.json", "Dates that come round each year", "Politics, War Room, Groups", 365, "Rules, not figures; no sources kept."),
    ("history.json", "Each theater's road to war", "PROSE", 180, "Entries end in August 2024; each edition adds its own events after them. Each entry and leader carries the day it was last checked (18 November 2026, Minsk I 25 November, from the file's history)."),
    ("adiz-world.json", "Air defence identification zones from each country's AIP", "Maps", 365, ""),
    ("groups.json", "Groups' members and sources", "Groups", 180, "Rosters checked 22 November 2026 (the UN's 30 October). AUKUS, Five Eyes and Quad source pages added and their rosters read by the user 27 November 2026; BRICS's 11 members (Saudi Arabia added) as its official site lists them, read by the user 27 November 2026."),
    ("conflict-facts.json", "War Room theaters' places, parties, war starts, front points and Wikidata ids", "War Room maps, PROSE", 180,
     "Split from conflicts.json on 27 November 2026 (conflicts.json keeps the theaters' settings). Places are checked against GeoNames (Tests page, Evidence store)."),
    ("disputed.json", "Territories whose status a map must state, each with its UN record", "PROSE map checks", 365, ""),
    ("key-facts.json", "Free keys' stated limits and lifetimes, each with its page", "Settings (Free keys)", 180, "No checked dates kept yet."),
    ("outlets.json", "Who owns each outlet", "Sources page", 365, "Moved from config.json on 27 November 2026; each outlet cites its own site."),
    ("unsc-subjects.json", "Security Council meetings bound to their subject by hand", "War Room, PROSE (UN lines)", 30,
     "S/PV.10270 and 10271 from the 22 November 2026 audits, not yet checked against the records; an entry stops counting once the UN Library lists the record's subjects."),
)


HAND_DATE_KEYS = ("checked", "copied")
HAND_DATE_ALSO = {"groups.json": ("as_of",)}     # a file whose own word for checked is another (a group's roster as_of)


def hand_dates(o, out=None, keys=HAND_DATE_KEYS):
    """Every "checked" and "copied" date in a hand-kept file, anywhere in it (and its own word for it, HAND_DATE_ALSO)."""
    out = [] if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            if k in keys and isinstance(v, str) and re.match(r"\d{4}-\d\d", v):
                out.append(v)
            hand_dates(v, out, keys)
    elif isinstance(o, list):
        for x in o:
            hand_dates(x, out, keys)
    return out


def hand_files(today=None):
    """Each hand-kept file: what it holds, who reads it, when it was last checked or copied, and whether it is due."""
    today = today or datetime.now(TZ).date()
    out = []
    for name, what, read_by, every, note in HAND_FILES:
        path = fact_path(name)
        try:
            with open(path, encoding="utf-8") as f:
                ds = hand_dates(json.load(f), keys=HAND_DATE_KEYS + HAND_DATE_ALSO.get(name, ()))
            err = ""
        except (OSError, ValueError) as e:
            ds, err = [], str(e)[:120]
        last = max(ds) if ds else ""
        try:
            days = (today - datetime.fromisoformat(last[:10] if len(last) >= 10 else last + "-01").date()).days if last else None
        except ValueError:
            days = None
        out.append({"file": name, "what": what, "read_by": read_by, "every": every, "note": note, "checked": last, "days": days,
                    "due": days is None or days > every, "error": err})
    return out


# What this file adds, for `from piquet.system import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
