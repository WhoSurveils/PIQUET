"""The baseline plan: one press fills the starting data of every page picked (the news, each news page, the War Room's
theater figures and 180 days of incidents, the official feeds, the military balance, Commands, the S2 CIP, map layers
and active traces). It is laid out over time so GDELT is never pushed into a cooldown and the line is never flooded:
GDELT searches spaced out with rests between heavy steps, long downloads held to a pace in megabytes an hour, and
under a daily cap, what does not fit today waits for tomorrow. The total is estimated before it starts.

Part of intel.py's program: imported by it, after the scheduler."""
# stdlib
import math, os, threading, time, traceback
from datetime import datetime, timedelta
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
from piquet.system import *  # noqa: F401,F403
from piquet.scheduler import *  # noqa: F401,F403

_SHARED = set(globals())

# ================================================================ baseline plan
# One press fills every picked page's starting data: its steps, laid out in time so GDELT rests and the line is
# paced, the total estimated first, run in the background with Stop and Go on.
BP ={"run": False, "stop": False, "cur": ""}
BP_GAP = 30              # seconds between GDELT searches while the plan runs (8 usually)
BP_REST = 60             # seconds between steps
BP_GDELT_HEAVY = 20      # a step with this many GDELT searches or more...
BP_GDELT_REST = 600      # ...is followed by this long before the next GDELT step
BP_RATE_MBS = 1.0        # megabytes a second assumed for timing a download
BP_DAY_SHARE = 0.8       # the share of a daily cap the plan may use, leaving room for the scheduled pulls
BP_PACES = {"gentle": 100, "normal": 300, "fast": 0}   # megabytes an hour; 0 is no hold
BP_WAIT_TASK = 1800      # how long a step waits for a pull already running
# The pull each kind of step runs under, for Stop to stop only the plan's own.
BP_TASKS = {"news": "all", "page": "modules", "baseline": "baseline", "official": "official", "firms": "firms", "strikes": "strikes", "commands": "commands",
            "cip": "cip", "maplayers": "maplayers", "traces": "traces"}


def bp_pull_mb(name, rows, model, u, share=1.0):
    """A pull's megabytes, as the estimate popup gives them: measured or calibrated when known, else the model."""
    r = rows.get(name) or {}
    mb = r.get("mb_run") or (model[name](u["every"].get(name) or 60) if name in model else 0.0)
    return round(mb * share, 2)


def bp_pages():
    """Each page the plan can fill with its steps: [{id, name, steps: [{id, label, mb, gdelt, secs, filled}]}].
    A step whose data is already there (a theater's figures, the incidents, the balance) says when and is skipped."""
    u, p = usage_cfg(), profile()
    rows = {r["task"]: r for r in usage_estimate(u, p)["rows"]}
    model = usage_model(u, p)[0]
    step = lambda sid, label, mb, gdelt=0, secs=60, filled=None: {"id": sid, "label": label, "mb": round(mb, 2), "gdelt": int(gdelt),
                                                                   "secs": secs, "filled": filled}
    out = []
    searches = len(gdelt_search_terms()) if u.get("gdelt_via") == "search" else 0
    out.append({"id": "news", "name": "News", "steps": [
        step("news", "Refresh everything: The Wire, GDELT, the core sites and your AO",
             sum(bp_pull_mb(n, rows, model, u) for n in NEWS_PULLS), searches, 600)]})
    on = enabled_modules(p)
    if on:
        st = []
        for m in on:
            d = module_def(m)
            k = max(1, math.ceil(len(d["terms"]) / 8)) if d["terms"] else 1
            if m in ("religion", "sports"):
                k = max(1, len(interest_picks(m, p)))
            st.append(step("page:" + m, d["name"], bp_pull_mb("modules", rows, model, u, 1 / len(on)), k, 60))
        out.append({"id": "pages", "name": "Your pages", "steps": st})
    th = load_theaters()
    if th:
        st = []
        for t in th:
            at = (kv_get("baseline:" + t["id"], {}) or {}).get("at")
            st.append(step("baseline:" + t["id"], f"Figures to date: {t['name']}", SEARCH_MB * FRAMING, 1, 15, at))
        searches_i, days = incbf_plan([t["id"] for t in th], incbf_state())
        mb = (len(searches_i) * SEARCH_MB + len(days) * INCBF_FILE_MB) * FRAMING
        st.append(step("incbf", f"Incidents, the last 180 days: {len(searches_i)} GDELT searches, {len(days)} daily event files",
                       mb, len(searches_i), 60, None if searches_i or days else (incbf_state().get("at") or time.time())))
        st.append(step("official", "Deployments, fleet, ISW's front, ADIZ zones, CFR, UCDP and the calendars", bp_pull_mb("official", rows, model, u) + 3.0, 0, 180))
        if free_key("firms") and plugins().get("firms", True):
            st.append(step("firms", f"Fires: each theater's heat spots of the last two days (NASA FIRMS)", firms_mb(), 0, 30 + 2 * len(th),
                           (kv_get("firms") or {}).get("at") if time.time() - ((kv_get("firms") or {}).get("at") or 0) < FIRMS_EVERY else None))
        s2at = min([x.get("at") or 0 for x in (kv_get("s2_strike_state") or {}).values()] or [0])
        st.append(step("strikes", "Strike counts: S2's kinetic layers in full" + (", and the Ukrainian Air Force's daily figures (Kaggle)" if free_key("kaggle") else ""), strikes_mb(), 0, 60, s2at or None))
        out.append({"id": "war", "name": "War Room", "steps": st})
    m = bal_meta()
    out.append({"id": "balance", "name": "Military balance and war costs", "steps": [
        step("balance", "SIPRI, the World Bank, NATO, Oryx, aid, Kiel and arms sales", sum(x["mb"] for x in bal_estimate()), 0, 300,
             m.get("checked") if m.get("on") else None)]})
    g = kv_get("geo") or {}
    out.append({"id": "geo", "name": "Place names", "steps": [
        step("geo", "GeoNames' towns and their other names, once", 0.0 if os.path.exists(geo_path()) else GEO_MB * FRAMING, 0, 120,
             g.get("downloaded") if g.get("n") else None)]})
    from piquet.provinces import prov_estimate, prov_theater_countries  # imported when called: defined later
    pmb, pwant = prov_estimate(prov_theater_countries())
    out.append({"id": "provinces", "name": "Province outlines", "steps": [
        step("provinces", f"geoBoundaries' provinces for the theaters' countries, once ({len(pwant)} to get), for the maps' click to zoom",
             pmb * FRAMING, 0, 20 + 3 * len(pwant), None if pwant else time.time())]})
    out.append({"id": "commands", "name": "Commands", "steps": [
        step("commands", "Each command's news, commanders and posture", com_estimate(None) * FRAMING, 0, 120)]})
    st = [step("cip", "The S2 CIP", bp_pull_mb("cip", rows, model, u), 0, 60)]
    if plugins().get("maplayers") and ml_list():
        st.append(step("maplayers", f"Map layers ({len(ml_list())})", 0.5 * len(ml_list()) * FRAMING, 0, 60))
    out.append({"id": "cip", "name": "S2 CIP and map layers", "steps": st})
    act = [t for t in traces_list() if t["status"] == "active"]
    if act:
        full = [trace_get(t["id"]) for t in act]
        n = sum(sum(len(x[2]) for x in trace_plan(t)) for t in full if t)
        out.append({"id": "traces", "name": "Traces", "steps": [
            step("traces", f"Active traces ({len(act)}): their searches and new reports", sum(t["est_mb"] for t in act), n, 300)]})
    return out


def bp_schedule(steps, pace="normal", start=None, day_used=None):
    """Lays the steps out in time. A GDELT step waits for the last one's searches and rest; a step with no searches
    fills the gap. Each takes its searches at BP_GAP apart, then its download at BP_RATE_MBS or the pace, whichever
    is slower. Under a daily cap, a step that would take the plan past its share of today starts after midnight.
    Returns the steps in run order, each with at and end, and the days it spans."""
    mbh = BP_PACES.get(pace, BP_PACES["normal"])
    st = budget_state()
    cap = st["day_cap"] / 1e6 * BP_DAY_SHARE if st["day_cap"] else 0
    t = start or time.time()
    used = (st["day"] / 1e6) if day_used is None else day_used
    day = datetime.fromtimestamp(t, TZ).date()
    gfree, left, out = t, [dict(s) for s in steps], []
    while left:
        # The earliest any step can start; ties keep the page order.
        s = min(left, key=lambda x: (max(t, gfree) if x["gdelt"] else t, left.index(x)))
        left.remove(s)
        at = max(t, gfree) if s["gdelt"] else t
        if datetime.fromtimestamp(at, TZ).date() != day:
            day, used = datetime.fromtimestamp(at, TZ).date(), 0.0
        if cap and used + s["mb"] > cap and used > 0:
            nxt = datetime.combine(day + timedelta(days=1), datetime.min.time(), TZ).timestamp() + 300
            at, day, used = nxt, day + timedelta(days=1), 0.0
        # The searches, then the download at the line's speed or the pace, whichever is slower.
        secs = s["gdelt"] * BP_GAP + s["mb"] / min(BP_RATE_MBS, mbh / 3600 if mbh else BP_RATE_MBS) + s["secs"]
        s.update(at=at, end=at + secs, over_day=bool(cap and s["mb"] > cap))
        used += s["mb"]
        out.append(s)
        t = s["end"] + BP_REST
        if s["gdelt"]:
            gfree = s["end"] + (BP_GDELT_REST if s["gdelt"] >= BP_GDELT_HEAVY else BP_REST)
    days = len({datetime.fromtimestamp(s["at"], TZ).date() for s in out})
    return out, days


def bp_state():
    st = kv_get("baseplan") or {}
    if st.get("state") == "running" and not BP["run"]:
        st = dict(st, state="stopped", msg=st.get("msg") or "Stopped when Piquet closed.")
    return st


def bp_view(picked=None, pace="normal"):
    """The pages with their steps, the plan for those picked (all with something to fill when none are named), its
    totals against the caps and its cost, and the plan running or last run."""
    pace = pace if pace in BP_PACES else "normal"
    pages = bp_pages()
    ids = [p["id"] for p in pages]
    picked = [x for x in (picked or ids) if x in ids]
    steps = [dict(s, page=p["id"]) for p in pages if p["id"] in picked for s in p["steps"] if not s["filled"]]
    plan, days = bp_schedule(steps, pace)
    mb = round(sum(s["mb"] for s in plan), 1)
    u, st = usage_cfg(), budget_state()
    price = u.get("price_gb") or 0
    left = st["month_cap"] - st["month"] if st["month_cap"] else None
    return {"pages": pages, "picked": picked, "pace": pace, "paces": BP_PACES, "gap": BP_GAP,
            "plan": [{k: s[k] for k in ("id", "page", "label", "mb", "gdelt", "at", "end", "over_day")} for s in plan],
            "mb": mb, "gdelt": sum(s["gdelt"] for s in plan), "start": plan[0]["at"] if plan else None,
            "end": plan[-1]["end"] if plan else None, "days": days,
            "cost": round(mb / 1000 * price, 2) if price else None,
            "month_left_mb": round(max(0, left) / 1e6, 1) if left is not None else None,
            "day_cap_mb": round(st["day_cap"] / 1e6 * BP_DAY_SHARE, 1) if st["day_cap"] else None,
            "blocked": budget_blocks(), "run": bp_state()}


def bp_wait_job(flag, stop_key="stop"):
    """Waits for a background fill (the incidents, the balance) to end; a Stop of the plan stops it too."""
    while flag["run"]:
        if BP["stop"] or standby():
            flag[stop_key] = True
        time.sleep(2)


def bp_run_step(sid):
    """Runs one step. True when it went through, False when it failed or was stopped, None when a pull already
    running held on past BP_WAIT_TASK."""
    k, _, arg = sid.partition(":")
    if k == "incbf":
        if INCBF["run"]:
            bp_wait_job(INCBF)
            if not any(incbf_plan([t["id"] for t in load_theaters()], incbf_state())):
                return True
        incbf_start("")
        bp_wait_job(INCBF)
        return incbf_state().get("state") == "done"
    if k == "provinces":
        from piquet.provinces import PROV_JOB, prov_fill, prov_theater_countries  # imported when called: defined later
        prov_fill(prov_theater_countries())
        bp_wait_job(PROV_JOB)
        return not PROV_JOB["error"]
    if k == "geo":
        if not GEO_RUN["run"]:
            geo_start()
        bp_wait_job(GEO_RUN)
        return geo_state().get("state") == "done"
    if k == "balance":
        if BAL_RUN["run"]:
            # A fill already going (from the tour, or a Balance tab) is waited for, not run twice.
            bp_wait_job(BAL_RUN)
            if bal_state().get("state") == "done":
                return True
        bal_start()
        bp_wait_job(BAL_RUN)
        return bal_state().get("state") == "done"
    fn = {"news": update_all, "page": lambda: modules_cycle(only=[arg]), "baseline": lambda: theater_baseline_crawl(arg),
          "official": official_cycle, "firms": lambda: firms_cycle(force=True), "strikes": lambda: strikes_cycle(force=True), "commands": lambda: commands_cycle(force=True), "cip": cip_cycle,
          "maplayers": lambda: ml_run(), "traces": trace_cycle}.get(k)
    if not fn:
        raise LookupError(f"No such step: {sid}")
    return task(BP_TASKS[k], fn, wait=BP_WAIT_TASK)


def bp_sleep_until(when, st, why):
    """Waits until when, or until the plan is stopped. Returns False when stopped."""
    if when - time.time() > 2:
        st["msg"] = why
        kv_set("baseplan", st)
    while time.time() < when:
        if BP["stop"] or standby():
            return False
        time.sleep(min(2.0, max(0.1, when - time.time())))
    return True


def bp_start(picked=None, pace="normal", resume=False):
    """Starts the plan in the background. resume: the stopped plan's steps not yet done, laid out again from now."""
    if BP["run"]:
        raise ValueError("The baseline plan is already running.")
    if standby():
        raise ValueError("Piquet is on standby. Press Resume first.")
    if pulls_paused():
        raise ValueError("Pulls are paused. Resume them first.")
    why = budget_blocks()
    if why:
        raise ValueError(why)
    old = bp_state()
    if resume:
        if old.get("state") != "stopped":
            raise ValueError("There is no stopped plan to go on with.")
        pace = old.get("pace", pace)
        steps = [s for s in old["steps"] if s.get("status") != "done"]
        by = {s["id"]: s for p in bp_pages() for s in p["steps"]}
        steps = [dict(by.get(s["id"], s), page=s["page"]) for s in steps]
        done = [s for s in old["steps"] if s.get("status") == "done"]
    else:
        v = bp_view(picked, pace)
        pace = v["pace"]
        by = {s["id"]: s for p in v["pages"] for s in p["steps"]}
        steps = [dict(by[s["id"]], page=s["page"]) for s in v["plan"]]
        done = []
    if not steps:
        raise ValueError("Nothing to fill: every page picked has its baseline.")
    plan, days = bp_schedule(steps, pace)
    st = {"state": "running", "pace": pace, "started": old.get("started") if resume else time.time(), "msg": "", "at": time.time(),
          "steps": done + [{"id": s["id"], "page": s["page"], "label": s["label"], "mb": s["mb"], "gdelt": s["gdelt"],
                            "at": s["at"], "end": s["end"], "status": ""} for s in plan]}
    kv_set("baseplan", st)
    BP.update(run=True, stop=False, cur="")

    def go():
        _WHO.kind = "app"
        PLAN_PACE.update(gap=float(BP_GAP), mbh=float(BP_PACES[pace]))
        last_end, gfree = 0.0, 0.0
        try:
            for s in st["steps"]:
                if s["status"] == "done":
                    continue
                when = max(s["at"], last_end + BP_REST, gfree if s["gdelt"] else 0)
                if not bp_sleep_until(when, st, f"Next: {s['label']}"):
                    break
                # A cap reached while it waits holds the plan until it resets, never fails it.
                while budget_blocks(manual=False):
                    if not bp_sleep_until(time.time() + 600, st, f"Waiting for the data cap: {budget_state()['why']}"):
                        break
                if BP["stop"] or standby():
                    break
                s.update(status="running", started=time.time())
                st["msg"] = ""
                BP["cur"] = s["id"]
                kv_set("baseplan", st)
                try:
                    ok = bp_run_step(s["id"])
                    s["status"] = "done" if ok else "busy" if ok is None else "stopped" if BP["stop"] else "failed"
                except Exception as e:
                    s.update(status="failed", msg=str(e)[:200])
                    record("baseplan", s["id"], "fail", f"Baseline plan: {s['label']} failed: {e}", traceback.format_exc())
                s["done_at"] = last_end = time.time()
                if s["gdelt"]:
                    gfree = last_end + (BP_GDELT_REST if s["gdelt"] >= BP_GDELT_HEAVY else BP_REST)
                kv_set("baseplan", st)
            left = [s for s in st["steps"] if s["status"] != "done"]
            stopped = BP["stop"] or standby() or any(s["status"] in ("", "stopped") for s in left)
            st.update(state="stopped" if stopped else "done",
                      msg=("Stopped by you." if BP["stop"] else "Stopped: Piquet went on standby." if standby() else "")
                      or (f"{len(left)} step{'s' if len(left) != 1 else ''} did not go through." if left else ""))
            record("baseplan", "run", "ok" if not left else "info",
                   f"Baseline plan {st['state']}: {sum(1 for s in st['steps'] if s['status'] == 'done')} of {len(st['steps'])} steps")
        except Exception as e:
            st.update(state="stopped", msg=str(e)[:200])
            record("baseplan", "run", "fail", f"Baseline plan stopped: {e}", traceback.format_exc())
        finally:
            PLAN_PACE.update(gap=0.0, mbh=0.0)
            st["at"] = time.time()
            kv_set("baseplan", st)
            BP.update(run=False, stop=False, cur="")
    threading.Thread(target=go, daemon=True, name="baseline plan").start()
    return bp_state()


def bp_stop():
    """Stops the plan, and the step it is on: a fill it started, or its pull."""
    if not BP["run"]:
        raise ValueError("The baseline plan is not running.")
    BP["stop"] = True
    k = BP["cur"].partition(":")[0]
    if k == "incbf":
        INCBF["stop"] = True
    elif k == "balance":
        BAL_RUN["stop"] = True
    elif BP["cur"] and STATE.get("busy") == BP_TASKS.get(k):
        PULL["stop"] = True
    return bp_state()


# What this file adds, for `from piquet.baseplan import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
