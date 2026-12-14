"""The scheduler: which pull runs when, pausing and standby, and the briefs on their times.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a file imported after this one imports it inside the function."""
# stdlib
import json, os, secrets, threading, time, traceback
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
from piquet.strikes import *  # noqa: F401,F403
from piquet.signals import *  # noqa: F401,F403
from piquet.advisor import *  # noqa: F401,F403
from piquet.turnover import *  # noqa: F401,F403
from piquet.stack import *  # noqa: F401,F403
from piquet.system import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ scheduler

def _enc_cycle():
    from piquet.encyclopedia import enc_cycle  # imported when called: defined later
    from piquet.encscopes import ships_keep  # imported when called: defined later
    ships_keep()
    enc_cycle()


def _prose_online():
    from piquet.encpages import lib_online_cycle  # imported when called: defined later
    lib_online_cycle()


def pulls_paused():
    """Pause all pulls: nothing is pulled or searched, but briefs, alerts, requests and pushes go on
    from what is stored. Kept in kv, so it lasts through restarts and a clean sweep."""
    return bool(kv_get("pulls_paused"))


def paused_pulls():
    """The pulls paused one by one: the scheduler and the pre-brief catch-up pass them by."""
    return set(kv_get("paused_pulls", []) or [])


def set_pulls_paused(on):
    kv_set("pulls_paused", time.time() if on else 0)
    if on and PULL["name"]:
        PULL["stop"] = True
    record("system", "pause", "info", "All pulls paused (button)" if on else "Pulls resumed (button)")
    log("pulls: all paused" if on else "pulls: resumed")
    return {"paused": bool(on), "stopping": PULL["name"] if on else ""}


def set_pull_paused(name, on):
    if name not in {n for n, _, _ in TASKS}:
        raise ValueError("Unknown pull")
    p = paused_pulls()
    p = p | {name} if on else p - {name}
    kv_set("paused_pulls", sorted(p))
    if on and PULL["name"] == name:
        PULL["stop"] = True
    record("system", "pause", "info", f"{pull_label(name)} {'paused' if on else 'resumed'} (button)")
    return {"paused_pulls": sorted(p)}


def stop_pull():
    """Stop the running pull at its next request, page, search or wait."""
    if not PULL["name"]:
        return 409, {"error": "Nothing is running."}
    PULL["stop"] = True
    log(f"{PULL['name']}: stop pressed, ending at its next step")
    return 202, {"stopping": PULL["name"]}


def skip_topic():
    if not PULL["topic"]:
        return 409, {"error": "No topic is being searched."}
    PULL["skip"] = PULL["topic"]
    log(f"topics: skip pressed on {PULL['topic']}")
    return 202, {"skipping": PULL["topic"]}


def task(name, fn, wait=0):
    """Run one pull. None when another one holds the lock (after waiting up to `wait` seconds),
    else True or False for how it went. ok:<name> and fail:<name> keep the last success and
    the last failure apart, so a brief can tell a pull that ran from one that failed."""
    if standby() and name != "purge":
        record("pull", name, "skip", f"{pull_label(name)} not run: {APP} is stopped. Resume it on the System page.")
        return False
    if pulls_paused() and name != "purge":
        record("pull", name, "skip", f"{pull_label(name)} not run: pulls are paused. Resume them on the System page.")
        return False
    if not (WORK.acquire(timeout=wait) if wait else WORK.acquire(blocking=False)):
        if wait:
            record("pull", name, "skip", f"Did not start: {STATE.get('busy') or 'another pull'} held on for {wait // 60} minutes")
        return None
    m0, p0, t0 = METER["by"]["pull"], METER["pages"], time.time()
    STATE["sub_bytes"] = 0
    out = {"status": "ok", "summary": "", "detail": ""}
    PULL.update(name=name, thread=threading.get_ident(), since=time.time(), topic="", stop=False, skip="", wait=None)
    pull_flag(name)
    try:
        STATE["busy"] = name
        got = fn()
        if PULL["stop"]:
            raise PullStopped("Stopped by you")
        out["summary"] = f"{pull_label(name)} finished" + (f", {got} new" if isinstance(got, int) and not isinstance(got, bool) else "")
        STATE["last"][name] = time.time()
        kv_set("ok:" + name, time.time())
        # A task can ask to run again sooner, as the walled lookup does after a rate limit.
        kv_set("task:" + name, STATE.pop("stamp:" + name, time.time()))
        # Posts stay off the news picture, so a social read needs no new analysis.
        if name not in ("purge", "social", "shows", "traces", "tripwires", "baseline"):
            pic = analyze()
            if name in ("gdelt", "tier1", "topics", "topic", "modules") and usage_cfg()["enrich"]:
                if enrich(pic):
                    analyze()
            try:
                notify_alerts()
            except Exception as e:
                log(f"alerts: {e}")
        return True
    except PullStopped:
        # Not a failure: stamped as run, so it waits for its next time instead of starting again at once.
        out.update(status="skip", summary=f"{pull_label(name)} stopped by you after {time.time() - t0:.0f}s")
        traffic_note("stop", out["summary"])
        kv_set("task:" + name, time.time())
        STATE.pop("stamp:" + name, None)
        PULL["stop"] = False
        try:
            analyze()  # what it found before the stop still counts
        except Exception as e:
            log(f"analysis after a stop: {e}")
        return False
    except Exception as e:
        out.update(status="fail", summary=f"{pull_label(name)} failed: {e}", detail=traceback.format_exc())
        log(f"{name} error: {e}")
        kv_set("fail:" + name, {"at": time.time(), "error": str(e)[:200]})
        # Stamp a failed run too. Otherwise the scheduler retries it every 20 seconds and the
        # pulls after it in the list never get a turn, which emptied whole pre-briefs.
        # A timed pull tries again in 15 minutes, a pre-brief pull at the next pre-brief.
        ev = next((every() for n, every, _ in TASKS if n == name), None)
        STATE.pop("stamp:" + name, None)
        kv_set("task:" + name, time.time() - ev + 900 if isinstance(ev, (int, float)) and ev > 900 else time.time())
        return False
    finally:
        # The lock is released whatever the bookkeeping does: a database write that failed here
        # once would have held it forever and stopped every pull and brief after.
        try:
            if name != "purge":
                used = METER["by"]["pull"] - m0
                record_run(name, max(0, used - STATE.get("sub_bytes", 0)), METER["pages"] - p0, time.time() - t0)
            else:
                used = 0
            record("pull", name, out["status"], out["summary"] or f"{pull_label(name)} finished", out["detail"],
                   secs=time.time() - t0, nbytes=max(0, used), pages=METER["pages"] - p0)
        except Exception as e:
            log(f"{name}: could not note the run: {e}")
        finally:
            STATE["busy"] = ""
            PULL.update(name="", thread=None, since=0.0, topic="", stop=False, skip="", wait=None)
            pull_flag(None)
            db_close_thread()
            WORK.release()


# A pull running, in a file the update script reads: an automatic update waits for it to finish rather than
# restarting Piquet under it (each install restarted the catch-up Tier 1 crawl from the start).
PULL_FLAG = os.path.join(DATA, "pull-busy")


def pull_flag(name):
    try:
        if name:
            with open(PULL_FLAG, "w") as f:
                f.write(f"{name} {int(time.time())}")
        elif os.path.exists(PULL_FLAG):
            os.remove(PULL_FLAG)
    except OSError:
        pass


def pull_label(name):
    return next((label for k, label, _, _ in USAGE_ROWS if k == name), {"purge": "Purge", "topic": "Topic crawl", "maplayers": "Map layers", "aircraft": "Military aircraft", "outages": "Internet outages", "tfr": "Flight restrictions", "satellites": "Satellites", "stack": "Stack Watch"}.get(name, name))


TASKS = [
    ("wire", lambda: sched_every("wire"), wire_cycle),
    ("gdelt", lambda: sched_every("gdelt"), gdelt_cycle),
    ("tier1", lambda: sched_every("tier1"), core_crawl),
    ("tier2", lambda: sched_every("tier2"), lambda: run_crawl(2)),
    ("promote", lambda: sched_every("promote"), promote),
    ("topics", lambda: sched_every("topics"), topics_cycle),
    ("walled", lambda: sched_every("walled"), walled_cycle),
    ("cip", lambda: sched_every("cip"), cip_cycle),
    # Strike counts: hourly; S2's kinetic layers once a day inside it (piquet/strikes.py).
    ("strikes", lambda: sched_every("strikes"), strikes_cycle),
    # Map layers: checked hourly, each read when its own hours (a day by default) have gone by.
    ("maplayers", lambda: 3600 if ml_list() else None, ml_cycle),
    ("trackers", lambda: sched_every("trackers"), trackers_cycle),
    # Military aircraft from adsb.lol: off until a pace is picked.
    ("aircraft", lambda: air_every() * 60 or None, air_cycle),
    # Satellites from CelesTrak: once a day while the layer is on (about 20 KB).
    ("satellites", lambda: SAT_EVERY if sat_on() else None, sat_cycle),
    # Internet outages from IODA: every 3 hours, a few tens of KB.
    ("outages", lambda: IODA_EVERY if plugins().get("ioda", True) else None, ioda_cycle),
    # Flight restrictions and airspace status from the FAA: every 15 minutes, a few tens of KB.
    ("tfr", lambda: TFR_EVERY if plugins().get("tfr", True) else None, tfr_cycle),
    ("official", lambda: sched_every("official"), official_cycle),
    ("modules", lambda: sched_every("modules"), modules_cycle),
    ("social", lambda: sched_every("social"), social_cycle),
    ("shows", lambda: sched_every("shows"), show_cycle),
    ("ao", lambda: sched_every("ao"), ao_cycle),
    ("feeds", lambda: sched_every("feeds"), feeds_cycle),
    ("traces", lambda: sched_every("traces"), trace_cycle),
    ("focus", lambda: sched_every("focus"), focus_cycle),
    ("profiles", lambda: sched_every("profiles"), entities_cycle),
    ("tripwires", lambda: sched_every("tripwires") if trip_dossiers() else None, trip_cycle),
    ("commands", lambda: sched_every("commands"), commands_cycle),
    # AbuseIPDB's rating of this address for the IP reputation estimate: once a day, only with its key.
    ("ipcheck", lambda: 86400 if free_key("abuseipdb") else None, abuse_check),
    ("baseline", lambda: sched_every("baseline"), theater_baseline_crawl),
    # Stack Watch: every few hours (6 by default) while the stack holds anything (piquet/stack.py).
    ("stack", lambda: sw_every() if sw_active() else None, stack_cycle),
    # Hourly while the disk is short, so the machine never fills up; every 6 hours otherwise.
    ("purge", lambda: 3600 if "disk" in (host_strain() or "") else 6 * 3600, purge_cycle),
]


def update_all():
    """The Wire, GDELT and the core crawl, one after another. Each counts as its own run,
    and one that fails does not stop the others."""
    for name in ("wire", "gdelt", "tier1", "ao"):
        STATE["busy"] = f"update all: {name}"
        t0 = time.time()
        try:
            got = dict((n, f) for n, _, f in TASKS)[name]()
            kv_set("ok:" + name, time.time())
            record("pull", name, "ok", f"{pull_label(name)} finished (Refresh everything)"
                   + (f", {got} new" if isinstance(got, int) and not isinstance(got, bool) else ""), secs=time.time() - t0)
        except PullStopped:
            raise
        except Exception as e:
            kv_set("fail:" + name, {"at": time.time(), "error": str(e)[:200]})
            record("pull", name, "fail", f"{pull_label(name)} failed (Refresh everything): {e}", traceback.format_exc(),
                   secs=time.time() - t0)
            log(f"update all: {name} error: {e}")
        kv_set("task:" + name, STATE.pop("stamp:" + name, time.time()))


def pull_needed_since(every, start):
    """The time a news pull must have succeeded after for a brief built now: the start of the
    pre-brief hour for one set to before each brief, or one interval (plus 15 minutes of slack)
    for a timed one."""
    return start if every == "brief" else time.time() - every - 900


def prebrief_catchup(start):
    """Before a brief is built, run any pull that did not get its turn in the hour before it,
    so the brief never goes out on The Wire alone. With brief_retry on (the default), a news
    pull that failed or never succeeded in time is run again, waiting for any pull already
    running, and tried a second time if it fails."""
    retry = usage_cfg()["brief_retry"]
    record("brief", "catchup", "info", "Checking the pulls worked before the brief"
           + ("" if retry else " (retry is off: only missed pulls run)"))
    held = paused_pulls()
    for name, every, fn in TASKS:
        ev = every()
        if not ev or name in held:
            continue
        if not retry:
            if ev == "brief" and (kv_get("task:" + name, 0) or 0) < start:
                log(f"brief: {name} missed the pre-brief hour, pulling it now")
                task(name, fn)
            continue
        if ev != "brief" and name not in NEWS_PULLS:
            continue
        need = pull_needed_since(ev, start)
        for attempt in range(2):
            if (kv_get("ok:" + name) or 0) >= need:
                break
            if attempt:
                time.sleep(30)
            log(f"brief: {name} has not succeeded since {fmt_local(need)}, pulling it now"
                + (" (second try)" if attempt else ""))
            if task(name, fn, wait=900) is None:
                log(f"brief: {name} could not start, another pull held on for 15 minutes")
                break


def announce_update():
    """Once Piquet is running on new code, push what changed: the commit messages since the
    version it last announced. The first run only records the version."""
    cur = VERSION["commit"]
    last = kv_get("announced_commit")
    if last == cur or time.time() < (kv_get("announce_retry") or 0):
        return
    if not last:
        # First run with update notices. The update that brought this code (a reset or a
        # fast-forward) left the version before it in ORIG_HEAD, so announce from there.
        r = git("rev-parse", "--short", "ORIG_HEAD", timeout=10)
        prev = r.stdout.strip() if r.returncode == 0 else ""
        if not prev or prev == cur or git("merge-base", "--is-ancestor", prev, cur, timeout=10).returncode != 0:
            kv_set("announced_commit", cur)
            return
        last = prev
    if not any(wants(d, "update") for d in dossiers()):
        kv_set("announced_commit", cur)
        return
    # Each commit's title, plus the "- " lines of its message, which say what changed in plain words.
    r = git("log", "--no-merges", "--format=%x1e%s%x1f%b", f"{last}..{cur}", timeout=10)
    if r.returncode != 0 or not r.stdout.strip():
        r = git("log", "-1", "--format=%x1e%s%x1f%b", timeout=10)
    lines = []
    for entry in (r.stdout.split("\x1e") if r.returncode == 0 else [])[1:16]:
        subject, _, body = entry.partition("\x1f")
        lines.append(f"- {subject.strip()}")
        lines += ["  " + x.strip() for x in body.splitlines()
                  if x.strip().startswith("- ") and not x.strip().lower().startswith("- co-authored")]
    text = "\n".join(lines)[:3500] or "New code is running."
    # Recorded first, so a notice goes out at most once per version even if the send is slow
    # or fails after it was delivered.
    kv_set("announced_commit", cur)
    try:
        record("update", "installed", "ok", f"Now running {cur} ({VERSION['date']}), after {last}", text)
        send_push(f"{APP} updated to {cur} ({VERSION['date']})", text, lan_url(), "low", what="update")
        log(f"update notice sent: {last} -> {cur}")
    except Exception as e:
        log(f"update notice not sent: {e}")


def brief_due_kind(now):
    """The brief whose time has most recently passed: the one that covers right now."""
    past = [(now.replace(hour=int(t[:2]), minute=int(t[3:]), second=0, microsecond=0), k)
            for k, t in brief_times().items()]
    done = [x for x in past if x[0] <= now]
    return max(done)[1] if done else max(past)[1]


def midday_once():
    """One time, on the update that adds the mid-day brief: whoever gets briefs gets it too."""
    if kv_get("migrated:midday"):
        return
    kv_set("migrated:midday", time.time())
    n = notify_cfg()
    if n.get("briefs") and "MD" not in n["briefs"]:
        n["briefs"] = [k for k in BRIEF_NAMES if k in set(n["briefs"]) | {"MD"}]
        kv_set("notify", n)
        log("notifications: mid-day brief added")


def analyst_once():
    """One time, on the update that adds the controls page: every dossier taking briefs gets an
    Analyst brief of the last 24 hours, with The Wire and its controls page. It waits until The
    Wire and the picture are fresh since the start (at most 30 minutes), so it is current."""
    if kv_get("migrated:analyst24"):
        return
    fresh = (kv_get("ok:wire") or 0) > STARTED and PICTURE.get("clusters")
    if not fresh and not (time.time() - STARTED > 1800 and PICTURE.get("clusters")):
        return
    kv_set("migrated:analyst24", time.time())
    targets = [d for d in dossiers() if wants(d, "brief")]
    if not targets:
        return
    b = make_brief("CUR", pic=PICTURE, opts={"hours": 24, "layout": "analyst", "label": "24h, Analyst"})
    res = {"at": time.time(), "to": [], "skipped": [], "failed": []}
    for d in targets:
        try:
            (res["to"] if deliver_brief(d, b) else res["skipped"]).append(d["name"])
        except Exception as e:
            res["failed"].append(d["name"])
            log(f"analyst brief to {d['name']}: {e}")
    record("brief", "CUR", "ok" if res["to"] else "fail" if res["failed"] else "skip",
           delivery_text("One-time Analyst brief of the last 24 hours", res))


def request_topic_once():
    """Phones set up before requests existed get a request topic of their own."""
    n = notify_cfg()
    if n["ntfy_topic"] and not n.get("ntfy_req_topic"):
        n["ntfy_req_topic"] = new_topic(n.get("ntfy_server") or NTFY, "watchreq-")
        kv_set("notify", n)
        log("requests: made a request topic")


def briefs_only_once():
    """One time, on the update that adds it: every subscription gets the briefs and nothing
    else, then a brief of what is happening now is built and pushed. Every other kind of
    message can be turned back on under Settings, What to send."""
    if kv_get("migrated:briefs_only"):
        return
    kv_set("migrated:briefs_only", time.time())
    n = notify_cfg()
    n.update(alert_levels=[], alert_local=False, modules=[], hot_topics=False, handoffs=False, updates=False,
             briefs=list(BRIEF_NAMES))
    if n["ntfy_topic"]:
        n["channels_brief"] = sorted(set(n.get("channels_brief") or []) | {"push"})
    kv_set("notify", n)
    kv_set("social", [dict(a, alert=False) for a in kv_get("social", []) or []])
    kv_set("announced_commit", VERSION["commit"])
    log("notifications: set to briefs only")
    now = datetime.now(TZ)
    kind = brief_due_kind(now)
    try:
        with WORK:
            b = make_brief(kind)
        kv_set("sent:" + b["id"], time.time())
        notify_brief(b)
        log(f"notifications: pushed a current {b['title'].lower()}")
    except Exception as e:
        log(f"notifications: current brief: {e}")


BRIEF_RETRY = {}  # brief id (or handoffs, simply cyber) -> when a failed one may be tried again


IPR_WATCH = {"at": 0}


LAST_RUN = {"name": "", "start": 0.0, "end": 0.0}


def brief_missed(kind, due, bid):
    """a brief whose three-hour window ran out while one pull held the scheduler (they share it: the loop checks
    the briefs only between pulls) is noted on the Log once, with that pull, instead of passing without a word. Only
    then: a window that passed on standby, while Piquet was off, or with no pull over its end is not noted."""
    end = due.timestamp() + 3 * 3600
    if not (LAST_RUN["name"] and LAST_RUN["start"] < end <= LAST_RUN["end"]):
        return False
    if kv_get("sent:" + bid) or kv_get("missed:" + bid) or db().execute("SELECT 1 FROM briefs WHERE id=?", (bid,)).fetchone():
        return False
    kv_set("missed:" + bid, time.time())
    if brief_takers(kind) and not brief_withheld(bid):
        brief_late_note(kind, due, bid, "missed", f"{pull_label(LAST_RUN['name'])} held {APP} past its three-hour window")
    record("brief", kind, "fail", f"{BRIEF_NAMES.get(kind, kind)} for {due:%H:%M} was not built: {pull_label(LAST_RUN['name'])} held the scheduler "
           f"from {datetime.fromtimestamp(LAST_RUN['start'], TZ):%H:%M} to {datetime.fromtimestamp(LAST_RUN['end'], TZ):%H:%M}, past its three-hour window.")
    return True


# A late brief tells its subscribers at 5 and 15 minutes (a delay notice, with why), and at 45
# minutes it is withheld (a notice, with why) and does not go out later that day.
BRIEF_LATE_STEPS = ((5, "delay"), (15, "delay"), (45, "withheld"))


def brief_takers(kind):
    return [d for d in dossiers() if d.get("active") and d.get("topic") and kind in ((d.get("sends") or {}).get("briefs") or [])]


def brief_late_why(kind, bid):
    """Why a brief is late, in words: the pull holding the scheduler, its build failing, or its build still running."""
    busy = STATE.get("busy") or ""
    if busy:
        what = pull_label(busy) if busy in {n for n, _, _ in TASKS} else busy
        since = PULL.get("since") or 0
        return f"{APP} is still pulling {what}" + (f" (since {datetime.fromtimestamp(since, TZ):%H%M})" if since else "")
    if BRIEF_RETRY.get(bid, 0) > time.time():
        r = db().execute("SELECT summary FROM events WHERE kind='brief' AND name=? AND status='fail' ORDER BY id DESC LIMIT 1", (kind,)).fetchone()
        return "the brief failed to build" + (f" ({r[0].split(': ', 1)[-1][:160]})" if r else "") + "; it is tried again every 15 minutes"
    if LAST_RUN["name"] and LAST_RUN["end"] > time.time() - 120:
        return f"{pull_label(LAST_RUN['name'])} ran until {datetime.fromtimestamp(LAST_RUN['end'], TZ):%H%M} and the brief is being built now"
    return "the brief is still being built"


def brief_late_note(kind, due, bid, step="delay", why=""):
    """A push to every dossier that takes this brief: late (with how late and why), withheld, or not sent."""
    name = BRIEF_NAMES.get(kind, kind)
    why = why or brief_late_why(kind, bid)
    late = int((time.time() - due.timestamp()) // 60)
    if step == "withheld":
        title = f"{name.upper()} WITHHELD"
        body = f"The {due:%H%M} {name.lower()} is withheld after {late} minutes: {why}. It will not go out today; the next brief goes at its usual time."
    elif step == "missed":
        title = f"{name.upper()} NOT SENT"
        body = f"The {due:%H%M} {name.lower()} did not go out today: {why}. The next brief goes at its usual time."
    else:
        title = f"{name.upper()} DELAYED"
        body = f"The {due:%H%M} {name.lower()} is {late} minutes late: {why}. It goes out as soon as it is ready."
    for d in brief_takers(kind):
        try:
            deliver(d, "notice", title if d["format"]["heading"] == "plain" else heading(d, title, "PRIORITY"), body, None, priority="default", pkey="notice")
        except Exception as e:
            log(f"brief delay notice to {d['name']}: {e}")
    record("brief", kind, "warn", f"{title.capitalize()}: {body}")


def brief_withheld(bid):
    return bool(kv_get("withheld:" + bid))


def brief_delay_check(now=None):
    """Each late brief's notices, at BRIEF_LATE_STEPS minutes past its time, each once, until it is sent. Never on
    standby; only for briefs some dossier takes. Returns the steps sent now, as (brief id, step)."""
    if standby():
        return []
    now = now or datetime.now(TZ)
    out = []
    for kind, hhmm in brief_times().items():
        due = brief_slot(hhmm, now)
        bid = brief_id(kind, due)
        late = (now - due).total_seconds() / 60
        if late >= 180 or kv_get("sent:" + bid) or brief_withheld(bid) or not brief_takers(kind):
            continue
        done = kv_get("delaynote:" + bid) or 0
        due_steps = [i for i, (m, _) in enumerate(BRIEF_LATE_STEPS) if late >= m]
        if not due_steps or due_steps[-1] < done:
            continue
        i = due_steps[-1]                      # only the newest step reached: a watcher that slept never sends a burst
        step = BRIEF_LATE_STEPS[i][1]
        kv_set("delaynote:" + bid, i + 1)
        if step == "withheld":
            kv_set("withheld:" + bid, time.time())
        brief_late_note(kind, due, bid, step)
        out.append((bid, step))
    return out


def brief_delay_loop():
    while True:
        db_close_thread()
        try:
            brief_delay_check()
        except Exception as e:
            log(f"brief delay watch: {e}")
        time.sleep(60)


def scheduler():
    if not kv_get("migrated:sent_marks"):
        # Briefs from before sends were recorded have already gone out.
        for (bid,) in db().execute("SELECT id FROM briefs").fetchall():
            kv_set("sent:" + bid, time.time())
        kv_set("migrated:sent_marks", time.time())
    try:
        briefs_only_once()
        midday_once()
        request_topic_once()
        dossiers()
    except Exception as e:
        log("briefs only:", e)
    err = apply_update_timer()
    if err:
        log(err)
    up = update_available()
    if up and git("merge-base", "--is-ancestor", up["commit"], "HEAD", timeout=10).returncode == 0:
        kv_set("update_available", None)  # installed since, by the Update button or by hand
    apply_journal_cap()
    apply_update_script()
    # The scheduler runs pulls on this thread, so a late brief is noticed from another (brief_delay_check).
    threading.Thread(target=brief_delay_loop, daemon=True, name="brief-delay").start()
    while True:
        db_close_thread()   # each time round: this thread never ends, so nothing else would close what it opened
        if standby():
            time.sleep(20)
            continue
        try:
            announce_update()
            if time.time() - IPR_WATCH["at"] >= 60:
                IPR_WATCH["at"] = time.time()
                try:
                    ipr_watch()
                except Exception as e:
                    log(f"ip reputation watch: {e}")
            if update_check_due():
                threading.Thread(target=daily_update, daemon=True, name="update-check").start()
            try:
                analyst_once()
            except Exception as e:
                log(f"analyst brief: {e}")
            now = datetime.now(TZ)
            for kind, hhmm in brief_times().items():
                due = brief_slot(hhmm, now)
                bid = brief_id(kind, due)
                if now >= due + timedelta(hours=3):
                    brief_missed(kind, due, bid)
                    continue
                if not due <= now or time.time() < BRIEF_RETRY.get(bid, 0) or brief_withheld(bid):
                    continue
                try:
                    row = db().execute("SELECT data, created FROM briefs WHERE id=?", (bid,)).fetchone()
                    if row and row[1] < due.timestamp() - 600 and not kv_get("sent:" + bid):
                        row = None  # Built by hand before its time. Build it again now, with what came in since.
                    if not row:
                        if not over_budget() and kind in pull_briefs():
                            prebrief_catchup((due - timedelta(minutes=PULL_LEAD)).timestamp())
                        with WORK:
                            b = make_brief(kind, due=due)
                    elif not kv_get("sent:" + bid):
                        # Built, but Piquet restarted (an update, say) before it went out.
                        b = json.loads(row[0])
                    else:
                        continue
                except Exception as e:
                    # A brief that breaks must not hold up the other briefs, the pulls and the handoffs,
                    # nor be rebuilt every 20 seconds for three hours. Try it again in 15 minutes.
                    BRIEF_RETRY[bid] = time.time() + 900
                    record("brief", kind, "fail", f"{BRIEF_NAMES.get(kind, kind)} could not be built: {e}",
                           traceback.format_exc())
                    log(f"brief {bid}: {e}")
                    continue
                if brief_withheld(bid):
                    continue        # withheld while it was being built: its subscribers were told it will not go out
                kv_set("sent:" + bid, time.time())
                try:
                    notify_brief(b)
                except Exception as e:
                    record("brief", kind, "fail", f"{BRIEF_NAMES.get(kind, kind)} could not be sent: {e}", traceback.format_exc())
                    log(f"brief send: {e}")
            try:
                news_watch()
            except Exception as e:
                log(f"news watchdog: {e}")
            for name, fn in (("handoffs", handoff_cycle), ("simply cyber", sc_cycle), ("tearlines", tear_cycle), ("scheduled sends", sched_cycle), ("editorials", pub_cache_cycle), ("encyclopedia", _enc_cycle), ("prose online", _prose_online), ("search advisor", advisor_cycle), ("turnover brief", tb_capture)):
                if time.time() < BRIEF_RETRY.get(name, 0):
                    continue
                try:
                    fn()
                except Exception as e:
                    BRIEF_RETRY[name] = time.time() + 900  # not again for 15 minutes, so the Log is not flooded
                    record("system", "scheduler", "fail", f"Scheduler error in {name}: {e}", traceback.format_exc())
                    log(f"scheduler error in {name}:", e)
            over = over_budget()
            if over != STATE.get("over_budget"):
                STATE["over_budget"] = over
                if over:
                    log("data cap reached: scheduled updates paused until the cap resets or is raised")
            held = paused_pulls() | ({n for n, _, _ in TASKS if n != "purge"} if pulls_paused() else set())
            for name, every, fn in TASKS:
                if over and name != "purge" or name in held:
                    continue
                if task_due(name, every(), kv_get("task:" + name, 0) or 0):
                    if name in HEAVY_TASKS and host_strain():
                        continue  # waits for the machine; it runs once it recovers
                    if name in HEAVY_TASKS and now.hour in (adv_rules().get("quiet_hours") or []):
                        continue  # an hour the owner kept clear of heavy pulls (the search advisor's drops at one hour)
                    room = budget_room(name)
                    if room:
                        # Under a strict cap a pull that would cross it is skipped, not started and cut off.
                        kv_set("task:" + name, time.time())
                        record("pull", name, "skip", f"{pull_label(name)} skipped: {room}")
                        continue
                    t0 = time.time()
                    task(name, fn)
                    LAST_RUN.update(name=name, start=t0, end=time.time())
                    break
        except Exception as e:
            record("system", "scheduler", "fail", f"Scheduler error: {e}", traceback.format_exc())
            log("scheduler error:", e)
        time.sleep(20)


# What this file adds, for `from piquet.scheduler import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
