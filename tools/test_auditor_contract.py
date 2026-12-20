#!/usr/bin/env python3
"""
test_auditor_contract.py - prove cron #90's audit contract is satisfiable AND
that the gate actually catches a breach.

WHY
---
A checker that only ever fails is a checker nobody trusts, and a contract nobody
can satisfy is a contract that gets skipped. This test does both:

  1. builds a synthetic audit (a status file + the digest that would be
     published) in the shape of a real 2026-11-03 run,
  2. runs `check_auditor_contract.py` over it and requires exit 0,
  3. then MUTATES that status file and that digest a dozen different ways and
     requires the gate to fail each time,
  4. and proves the standing roster self-check catches the EXACT bug it was
     written for: a live routine that is missing from the ground truth. The
     fixture is cron #26b - the routine that really was unmonitored on
     2026-11-03 while the audit reported `roster_desync: 0`.

USAGE
    python3 tools/test_auditor_contract.py

EXIT CODES
    0  all good
    1  a breach was not caught, or the contract cannot be met
"""

import copy
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CK = ROOT / "tools" / "check_auditor_contract.py"
RC = ROOT / "tools" / "auditor_roster_check.py"
GT = ROOT / "tools" / "schedule-ground-truth.json"

PASS, FAIL = "PASS", "FAIL"

# ----------------------------------------------------------------------------------
# a contract-shaped audit: one MISSING gap, one reconstructed artifact, one
# deliberate skip, and one routine on a three-fire streak.
# ----------------------------------------------------------------------------------
STATUS = {
    "audit_date_et": "2026-11-03",
    "audit_run_et": "2026-11-04T07:00:00-04:00",
    "origin_main_sha": "3a8c868",
    "due": 25,
    "delivered": 23,
    "missing": 1,
    "skipped_by_design_count": 1,
    "not_yet_fired": ["91-schedule-drift-guard"],
    "written_off": ["14-macro-calendar-week-ahead:2026-10-25"],
    "roster_gap": [],
    "skipped_by_design": [
        {"routine": "92a-preopen-catalyst-capture",
         "reason": "XAI_API_KEY unset - nothing written",
         "marker": "refs/skipped-markers/2026-11-03_SKIPPED_preopen_capture_0830.md"}
    ],
    "gaps": [
        {"routine": "25-ntrt-gap-brief-daily", "path": "ntrt/2026-11-02.md",
         "label": "MISSING", "cause": "platform_500", "gap_age_hours": 18.4, "streak": 1,
         "detail": "the 09:00 ET fire died with a platform 500 before writing; rebuilt "
                   "2026-11-03 03:21 ET from the archival sources"},
        {"routine": "20-eod-watchlist-csv-snapshot", "path": "us-eod/2026-11-02.csv",
         "label": "reconstructed", "cause": "delayed_replay", "gap_age_hours": 20.2,
         "streak": 1,
         "detail": "delayed replay, rebuilt 2026-11-03 03:48 ET from the TradingView scanner"},
        {"routine": "26b-agentic-pre-market-brief-refresh",
         "path": "daily-briefs/2026-11-02-pre-market-refresh.md",
         "label": "stalled", "cause": "quota_2056", "gap_age_hours": 26.1, "streak": 0,
         "detail": "the 09:20 ET fire was rejected on the Token Plan 5-hour window (2056) and "
                   "resumed in place; the artifact landed 1284 min after its schedule"},
    ],
    "routines": {
        "25-ntrt-gap-brief-daily": {"routine": "25-ntrt-gap-brief-daily",
                                     "state": "missing", "streak": 1,
                                     "delivery_latency_min": None},
        "20-eod-watchlist-csv-snapshot": {"routine": "20-eod-watchlist-csv-snapshot",
                                           "state": "missing", "streak": 1,
                                           "delivery_latency_min": None},
        "92a-preopen-catalyst-capture": {"routine": "92a-preopen-catalyst-capture",
                                          "state": "skipped_by_design", "streak": 0,
                                          "delivery_latency_min": None},
        "16-unusual-options-flow-daily": {"routine": "16-unusual-options-flow-daily",
                                          "state": "missing", "streak": 3,
                                          "delivery_latency_min": None},
        "26b-agentic-pre-market-brief-refresh": {"routine": "26b-agentic-pre-market-brief-refresh",
                                              "state": "delivered_late", "streak": 0,
                                              "delivery_latency_min": 1284.0},
        "15-earnings-reaction-scanner": {"routine": "15-earnings-reaction-scanner",
                                           "state": "delivered", "streak": 0,
                                           "delivery_latency_min": 28.4},
    },
    "audit_status": "gaps_found",
}

DIGEST = """audit: 2026-11-03 due=25 delivered=23 missing=1
gap: 25-ntrt-gap-brief-daily MISSING ntrt/2026-11-02.md — cause=platform_500 age_h=18.4 — the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET
gap: 20-eod-watchlist-csv-snapshot reconstructed us-eod/2026-11-02.csv — cause=delayed_replay age_h=20.2 — delayed replay, rebuilt 2026-11-03 03:48 ET from the TradingView scanner
gap: 26b-agentic-pre-market-brief-refresh stalled daily-briefs/2026-11-02-pre-market-refresh.md — cause=quota_2056 age_h=26.1 — the 09:20 ET fire was rejected on the Token Plan 5-hour window (2056) and resumed in place; the artifact landed 1284 min after its schedule
skipped: 92a-preopen-catalyst-capture XAI_API_KEY unset - nothing written — refs/skipped-markers/2026-11-03_SKIPPED_preopen_capture_0830.md
streak: 16-unusual-options-flow-daily 3 consecutive missed fires
push: ok (verified)
errors: 0
"""

# The SAME audit, on the state of the world on 2026-11-03: #26b was live on the
# scheduler but absent from the ground truth, so the auditor could not see it.
STATUS_ROSTER_GAP = copy.deepcopy(STATUS)
STATUS_ROSTER_GAP["roster_gap"] = [
    {"name": "26b-agentic-pre-market-brief-refresh-0920.md", "task_id": "459637559267655"}
]
DIGEST_ROSTER_GAP = DIGEST.replace(
    "streak: 16-unusual-options-flow-daily 3 consecutive missed fires",
    "roster_gap: 26b-agentic-pre-market-brief-refresh-0920.md (task 459637559267655) "
    "is live but not in schedule-ground-truth.json\n"
    "streak: 16-unusual-options-flow-daily 3 consecutive missed fires")

# A saved `cron_read view=list` payload with the live fleet shape. 26b IS live
# here - that is the bug the roster check exists to catch.
TASKS = {
    "response": {
        "tasks": [
            {"task_id": "457172664209604", "cron_name": "06-stock-screener-pattern-study-backlog.md",
             "schedule": "0 15 * * 6", "timezone": "America/New_York", "enabled": True},
            {"task_id": "457957802930526", "cron_name": "90-delivery-auditor.md",
             "schedule": "0 7 * * *", "timezone": "America/New_York", "enabled": True},
            {"task_id": "459637559267655",
             "cron_name": "26b-agentic-pre-market-brief-refresh-0920.md",
             "schedule": "20 9 * * 1-5", "timezone": "America/New_York", "enabled": True},
            {"task_id": "460347811242340",
             "cron_name": "@self-reminder/47324930516ac460be184774e9643c3ebdf9809f883aced257cbe54a0e0e4ded",
             "schedule": "", "timezone": "", "enabled": True},
            {"task_id": "459969348174190", "cron_name": "verify-cron12-window-roll-2026-11-05",
             "schedule": "", "timezone": "America/New_York", "enabled": True},
        ],
        "has_more": False,
    }
}

# The engine's own measurement of the tree, for the GAP LIFECYCLE check. The
# fixture audit says `ntrt/2026-11-02.md` is MISSING and `us-eod/2026-11-02.csv`
# is a RECONSTRUCTION, so the measurement that agrees with it is "the first is
# absent, the second is present". Flip either and the status file is caught
# telling a story the measurement does not support.
METRICS_OK = {
    "path_presence": {
        "ntrt/2026-11-02.md": False,
        "us-eod/2026-11-02.csv": True,
        "daily-briefs/2026-11-02-pre-market-refresh.md": True,
    },
    "prior_gaps": [],
}

RESULTS = []


def record(ok, name, detail=""):
    RESULTS.append((PASS if ok else FAIL, name, detail))
    return ok


def run_checker(tmp, status, digest, tasks=None, prompt=None, ground_truth=None,
                procedure=None, contract=None, metrics=None):
    s = tmp / "status.json"
    s.write_text(json.dumps(status, indent=1), encoding="utf-8")
    d = tmp / "digest.txt"
    d.write_text(digest[0] if isinstance(digest, list) else digest, encoding="utf-8")
    cmd = [sys.executable, str(CK), "--status", str(s), "--reply", str(d)]
    if tasks is not None:
        t = tmp / "tasks.json"
        t.write_text(json.dumps(tasks), encoding="utf-8")
        cmd += ["--tasks", str(t)]
    if ground_truth is not None:
        cmd += ["--ground-truth", str(ground_truth)]
    if prompt is not None:
        cmd += ["--prompt", str(prompt)]
    if procedure is not None:
        cmd += ["--procedure", str(procedure)]
    if contract is not None:
        cmd += ["--contract", str(contract)]
    if metrics is not None:
        m = tmp / "metrics.json"
        m.write_text(json.dumps(metrics), encoding="utf-8")
        cmd += ["--metrics", str(m)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    first = ""
    for line in p.stdout.splitlines():
        if line.startswith("FAIL "):
            first = line.strip()
            break
    return p.returncode, first or (p.stdout.strip().splitlines() or [""])[-1]


def expect_catch(tmp, name, mutate, cid=None):
    """Mutate the fixture and require the gate to fail (with one of `cid`)."""
    status = copy.deepcopy(STATUS)
    digest = [DIGEST]
    tasks = copy.deepcopy(TASKS)
    mutate(status, digest, tasks)
    rc, detail = run_checker(tmp, status, digest, tasks=tasks)
    if rc == 0:
        return record(False, name, "the gate returned exit 0")
    if cid:
        wanted = (cid,) if isinstance(cid, str) else tuple(cid)
        if not any(c in detail for c in wanted):
            return record(False, name, f"failed with '{detail}', expected one of {wanted}")
    return record(True, name, detail)


def main():
    tmpdir = tempfile.mkdtemp(prefix="auditor-contract-")
    tmp = Path(tmpdir)

    print("=" * 78)
    print("cron #90 delivery-auditor contract — regression test")
    print("=" * 78)

    # --- 1. the contract is satisfiable -----------------------------------------
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS))
    record(rc == 0, "the contract-shaped audit passes the gate", detail)

    # --- 2. every breach must be caught ------------------------------------------
    def drop_cause(s, digest, t):
        s["gaps"][0]["cause"] = ""
    expect_catch(tmp, "a gap with an EMPTY cause is caught", drop_cause, "C04")

    def bad_cause(s, digest, t):
        s["gaps"][0]["cause"] = "the_weather_was_bad"
    expect_catch(tmp, "a gap with a cause outside the vocabulary is caught", bad_cause, "C04")

    def wrong_pair(s, digest, t):
        s["gaps"][0]["cause"] = "skipped_by_design"
    expect_catch(tmp, "a MISSING gap caused by skipped_by_design is caught", wrong_pair, "C05")

    def skip_and_missing(s, digest, t):
        s["gaps"].append({"routine": "92a-preopen-catalyst-capture",
                          "path": "preopen-feed/2026-11-03-0830.jsonl",
                          "label": "MISSING", "cause": "never_fired",
                          "gap_age_hours": 6.5, "streak": 1,
                          "detail": "the artifact was not published as the routine intended"})
        s["missing"] = 2
        digest[0] = digest[0].replace("missing=1", "missing=2")
    expect_catch(tmp, "a routine that skipped by design is never MISSING is caught",
                 skip_and_missing, "C09")

    def skip_no_reason(s, digest, t):
        s["skipped_by_design"][0]["reason"] = "   "
    expect_catch(tmp, "a skipped_by_design without a reason is caught", skip_no_reason, "C08")

    def no_age(s, digest, t):
        del s["gaps"][0]["gap_age_hours"]
    expect_catch(tmp, "a gap without gap_age_hours is caught", no_age, "C03")

    def no_streak(s, digest, t):
        del s["gaps"][0]["streak"]
    expect_catch(tmp, "a gap without streak is caught", no_streak, "C03")

    def bad_streak(s, digest, t):
        s["gaps"][0]["streak"] = "two"
    expect_catch(tmp, "a gap with a non-integer streak is caught", bad_streak, "C07")

    def bad_count(s, digest, t):
        s["missing"] = 5
    expect_catch(tmp, "a missing count that disagrees with the gaps is caught",
                 bad_count, "C10")

    def digest_no_cause(s, digest, t):
        digest[0] = digest[0].replace("cause=platform_500 age_h=18.4",
                                       "the fire died with a platform 500")
    expect_catch(tmp, "a digest gap line without a cause is caught", digest_no_cause, "D04")

    # --- 2a. the GAP LIFECYCLE (C20/C21) ---------------------------------------
    # A gap is a statement about an artifact that is NOT there. If the engine
    # measured that path as present, the statement is false - and it is exactly
    # how cron #13's 2026-11-11 midweek calendar was carried across five audits
    # while nothing ever re-checked whether the path had appeared.
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              metrics=copy.deepcopy(METRICS_OK))
    record(rc == 0, "a status file that agrees with the engine's measurement passes the gate",
           detail)

    metrics_flip = copy.deepcopy(METRICS_OK)
    metrics_flip["path_presence"]["ntrt/2026-11-02.md"] = True
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              metrics=metrics_flip)
    record(rc != 0 and "C20" in detail,
           "a MISSING gap whose artifact the engine measured as PRESENT is caught", detail)

    metrics_flip = copy.deepcopy(METRICS_OK)
    metrics_flip["path_presence"]["us-eod/2026-11-02.csv"] = False
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              metrics=metrics_flip)
    record(rc != 0 and "C21" in detail,
           "a reconstructed gap whose artifact the engine measured as ABSENT is caught", detail)

    # --- 2a-2. the PROCEDURE's gap templates (P04) ----------------------------
    # The procedure says "publish each line VERBATIM". Two of its templates were
    # in a form the gate rejects - `ROSTER_DESYNC` instead of `roster_desync`, and
    # no `cause=`/`age_h=` at all - so following the procedure verbatim failed the
    # gate. The shipped procedure must be publishable, and a broken one must be
    # caught.
    real_proc = ROOT / "cloud-prompts" / "_shared" / "auditor-procedure.md"
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              procedure=str(real_proc))
    record(rc == 0, "the SHIPPED procedure's gap templates are in the contract's exact form",
           detail)

    bad_proc = tmp / "bad-procedure.md"
    # The REAL procedure with ONE template put back the way it was on 2026-11-15:
    # the uppercase label and the multi-word path. Everything else stays, so the
    # only thing the gate can complain about is the template.
    bad_proc.write_text(
        real_proc.read_text(encoding="utf-8").replace(
            "gap: <routine> roster_desync <path> — cause=cron_update_failed age_h=0 — <detail>",
            "gap: <routine> ROSTER_DESYNC <copy> — cause=cron_update_failed age_h=0 — <detail>"),
        encoding="utf-8")
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              procedure=str(bad_proc))
    record(rc != 0 and "P04" in detail,
           "a procedure whose gap template is not in the contract's form is caught", detail)

    # --- 2b. the 2026-11-12 additions: connection_error, the per-routine
    #        allowance (C17) and the degraded-artifact pairing (C18) ---------------

    # a MISSING whose fire produced NO model call at all is `connection_error`
    st = copy.deepcopy(STATUS)
    dg = copy.deepcopy(DIGEST)
    st["gaps"][0]["cause"] = "connection_error"
    dg = dg.replace("cause=platform_500 age_h=18.4", "cause=connection_error age_h=18.4")
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS))
    record(rc == 0, "a MISSING caused by connection_error passes the gate", detail)

    # C17: a routine over the allowance cannot be published as plain `delivered`
    def over_but_delivered(s, digest, t):
        s["routines"]["15-earnings-reaction-scanner"]["delivery_latency_min"] = 500.0
    expect_catch(tmp, "a delivery over the allowance published as 'delivered' is caught",
                 over_but_delivered, "C17")

    # C17: a routine UNDER the allowance cannot be published as `delivered_late`
    def under_but_late(s, digest, t):
        s["routines"]["26b-agentic-pre-market-brief-refresh"]["delivery_latency_min"] = 10.0
    expect_catch(tmp, "a delivery under the allowance published as 'delivered_late' is caught",
                 under_but_late, "C17")

    # C18: a degraded artifact is a failing delivery, published exactly once
    st = copy.deepcopy(STATUS)
    dg = copy.deepcopy(DIGEST)
    st["gaps"].append({"routine": "15-earnings-reaction-scanner",
                       "path": "earnings/2026-11-02-reactions.md",
                       "label": "present_but_empty", "cause": "push_failure",
                       "gap_age_hours": 18.4, "streak": 0,
                       "detail": "the artifact was not published as the routine intended"})
    dg = dg.replace("push: ok (verified)",
                    "gap: 15-earnings-reaction-scanner present_but_empty "
                    "earnings/2026-11-02-reactions.md — cause=push_failure age_h=18.4 — "
                    "the push landed a stub\npush: ok (verified)")
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS))
    record(rc == 0, "a degraded artifact published as present_but_empty passes the gate",
           detail)

    def stub_on_a_missing_routine(s, digest, t):
        s["gaps"].append({"routine": "25-ntrt-gap-brief-daily",
                          "path": "ntrt/2026-11-02.md",
                          "label": "present_but_empty", "cause": "push_failure",
                          "gap_age_hours": 18.4, "streak": 1,
                          "detail": "the artifact was not published as the routine intended"})
    expect_catch(tmp, "a degraded artifact on a MISSING routine is caught",
                 stub_on_a_missing_routine, "C18")

    def stub_double_reported(s, digest, t):
        # 25-ntrt already carries a MISSING gap. Make its state consistent with a
        # delivered file (so C14/C16/C17 stay quiet) and then publish a STUB for the
        # SAME routine: a routine cannot be both missing and degraded.
        s["routines"]["25-ntrt-gap-brief-daily"]["state"] = "delivered"
        s["routines"]["25-ntrt-gap-brief-daily"]["delivery_latency_min"] = 12.0
        s["gaps"].append({"routine": "25-ntrt-gap-brief-daily",
                          "path": "ntrt/2026-11-02.md",
                          "label": "present_but_empty", "cause": "push_failure",
                          "gap_age_hours": 18.4, "streak": 1,
                          "detail": "the artifact was not published as the routine intended"})
    expect_catch(tmp, "a routine published as both present_but_empty and MISSING is caught",
                 stub_double_reported, "C18")

    def digest_bad_cause(s, digest, t):
        digest[0] = digest[0].replace("cause=platform_500", "cause=it_broke")
    expect_catch(tmp, "a digest gap line with a cause outside the vocabulary is caught",
                 digest_bad_cause, "D04")

    def digest_count(s, digest, t):
        digest[0] = digest[0].replace("missing=1", "missing=2")
    expect_catch(tmp, "a digest whose counts disagree with the status file is caught",
                 digest_count, "D01")

    def digest_no_errors(s, digest, t):
        digest[0] = "\n".join(l for l in digest[0].splitlines()
                              if not l.startswith("errors:")) + "\n"
    expect_catch(tmp, "a digest without an errors line is caught", digest_no_errors, "D03")

    def digest_no_streak(s, digest, t):
        digest[0] = "\n".join(l for l in digest[0].splitlines()
                              if not l.startswith("streak:")) + "\n"
    expect_catch(tmp, "a routine with a three-fire streak that is not surfaced is caught",
                 digest_no_streak, "D10")

    def digest_skipped_as_gap(s, digest, t):
        digest[0] = digest[0].replace(
            "skipped: 92a-preopen-catalyst-capture XAI_API_KEY unset - nothing "
            "written — refs/skipped-markers/2026-11-03_SKIPPED_preopen_capture_0830.md",
            "gap: 92a-preopen-catalyst-capture MISSING "
            "preopen-feed/2026-11-03-0830.jsonl — cause=never_fired age_h=6.5")
    expect_catch(tmp, "a deliberate skip published as a MISSING gap is caught",
                 digest_skipped_as_gap, ("D06", "D08"))

    # --- 2b. the LATENCY dimension: a late delivery must be visible ------------------
    def late_without_gap(s, digest, t):
        # the audit measured the latency but published no 'stalled' line for it
        s["gaps"] = [g for g in s["gaps"] if g.get("label") != "stalled"]
        digest[0] = "\n".join(l for l in digest[0].splitlines()
                              if not l.startswith("gap: 26b-agentic")) + "\n"
    expect_catch(tmp, "a delivered_late routine with no 'stalled' gap line is caught",
                 late_without_gap, "C14")

    def stalled_not_late(s, digest, t):
        s["routines"]["26b-agentic-pre-market-brief-refresh"]["state"] = "delivered"
    expect_catch(tmp, "a 'stalled' gap line for a routine that is not delivered_late is caught",
                 stalled_not_late, "C14")

    def stalled_hidden_as_ok(s, digest, t):
        s["gaps"] = [g for g in s["gaps"]
                     if g.get("label") not in ("MISSING", "reconstructed")]
        digest[0] = "\n".join(l for l in digest[0].splitlines()
                              if not l.startswith("gap: 25-ntrt")
                              and not l.startswith("gap: 20-eod")) + "\n"
        digest[0] = digest[0].replace("missing=1", "missing=0")
        s["missing"] = 0
        s["audit_status"] = "ok"
    expect_catch(tmp, "a stalled delivery hidden behind audit_status ok is caught",
                 stalled_hidden_as_ok, "C13")

    def no_latency(s, digest, t):
        s["routines"]["26b-agentic-pre-market-brief-refresh"]["delivery_latency_min"] = None
    expect_catch(tmp, "a delivered routine with no delivery_latency_min is caught",
                 no_latency, "C16")

    def stalled_wrong_cause(s, digest, t):
        s["gaps"][2]["cause"] = "skipped_by_design"
    expect_catch(tmp, "a 'stalled' gap paired with a cause the label does not accept is caught",
                 stalled_wrong_cause, "C05")

    # --- 2b-2. the Token Plan wall: 2056 and 2067 are ONE class of cause -----
    # On 2026-11-20 the audit could not publish its own truthful finding: cron
    # #10's fire died on the 2056 wall, and `MISSING`+`quota_2056` failed the
    # gate's C05 three times. The procedure's STEP 4c table routes ANY
    # non-empty status_message on a due fire to MISSING, so a quota wall that
    # produced NOTHING is a MISSING gap.
    st = copy.deepcopy(STATUS)
    dg = copy.deepcopy(DIGEST)
    st["gaps"][0]["cause"] = "quota_2056"
    dg = dg.replace("cause=platform_500 age_h=18.4", "cause=quota_2056 age_h=18.4")
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS))
    record(rc == 0, "a MISSING caused by quota_2056 passes the gate", detail)

    # the same for a RETIRED gap: the retirement rule publishes `reconstructed`
    # with the cause of the ORIGINAL loss, and that original loss can be a
    # quota wall (the 2026-11-20 earnings reminder and reaction board).
    st = copy.deepcopy(STATUS)
    dg = copy.deepcopy(DIGEST)
    st["gaps"][1]["cause"] = "quota_2056"
    dg = dg.replace("cause=delayed_replay age_h=20.2", "cause=quota_2056 age_h=20.2")
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS))
    record(rc == 0, "a reconstructed gap caused by quota_2056 passes the gate", detail)

    # and the contract's own map is what says so - checked directly, so a
    # future edit that re-narrows it is caught here and not in a live audit.
    contract = json.loads((ROOT / "tools" / "auditor-contract.json").read_text(encoding="utf-8"))
    lc = contract.get("label_causes") or {}
    record("quota_2056" in (lc.get("MISSING") or []),
           "the contract allows quota_2056 to cause a MISSING gap")
    record("quota_2056" in (lc.get("reconstructed") or []),
           "the contract allows quota_2056 to cause a reconstructed gap")
    record(not any("quota_2056" in (lc.get(lbl) or [])
                   for lbl in ("present_but_empty", "partial", "stale")),
           "the contract still refuses quota_2056 for the degraded-artifact labels")
    record(all({"quota_2056", "quota_2067"} <= set(lc.get(lbl) or [])
               for lbl in ("stalled", "MISSING", "reconstructed", "never_delivered")),
           "the two Token Plan wall causes have the same label set")

    # --- 2c. the REPLY HYGIENE dimension (D11-D15, C22) -------------------------
    # Measured 2026-12-18: the audit published six gap lines of ~1,200 characters each
    # (~7 KB of prose), opened with a prose sentence that is not part of the contract,
    # and carried the timestamp "07:1x ET" - a shape that reads as a measurement and is
    # not one. Every gap carried a valid cause and a valid age, so the contract was
    # SATISFIED and the output was still bad. These checks are what makes the format
    # self-enforcing instead of relying on the auditor's discipline at 07:00.
    #
    # They are METHOD rules, so the gate enforces them only when the fetched procedure
    # teaches them - hence the procedure file in every call below.

    proc = ROOT / "cloud-prompts" / "_shared" / "auditor-procedure.md"
    proc_text = proc.read_text(encoding="utf-8") if proc.exists() else ""
    pproc = tmp / "procedure.md"
    pproc.write_text(proc_text, encoding="utf-8")

    # the contract-shaped audit with the procedure in place still PASSES
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              procedure=str(pproc))
    record(rc == 0, "the contract-shaped audit passes the gate with the procedure in place",
           detail)

    def hygiene(mutate):
        st = copy.deepcopy(STATUS)
        dg = [DIGEST]
        mutate(st, dg)
        return run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS), procedure=str(pproc))

    # --- D11: the published detail is bounded -----------------------------------
    def long_detail(s, digest):
        long = ("the 09:00 ET fire died with a platform 500 before writing; " * 12).strip()
        s["gaps"][0]["detail"] = long
        digest[0] = digest[0].replace(
            "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
            long)
    rc, detail = hygiene(long_detail)
    record(rc != 0 and "D11" in detail,
           "a gap line whose detail runs past the contract's bound is caught", detail)

    # --- D12: a placeholder where a measurement belongs --------------------------
    def placeholder_clock(s, digest):
        s["gaps"][0]["detail"] = ("the 09:00 ET fire died at 07:1x ET before writing; "
                                  "rebuilt 2026-11-03 03:21 ET")
        digest[0] = digest[0].replace(
            "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
            "the 09:00 ET fire died at 07:1x ET before writing; rebuilt 2026-11-03 03:21 ET")
    rc, detail = hygiene(placeholder_clock)
    record(rc != 0 and "D12" in detail,
           "a placeholder timestamp in the published detail is caught", detail)

    def placeholder_in_status(s, digest):
        # the PLACEHOLDER is only in the status file's detail (the archive), not in the
        # published line: the check must look at BOTH, because the archive is what a
        # later audit carries forward.
        s["gaps"][0]["detail"] = ("the 09:00 ET fire died at 07:0x ET before writing; "
                                  "rebuilt 2026-11-03 03:21 ET")
    rc, detail = hygiene(placeholder_in_status)
    record(rc != 0 and "D12" in detail,
           "a placeholder timestamp in the STATUS FILE's detail is caught", detail)

    def placeholder_date(s, digest):
        s["gaps"][0]["detail"] = ("the 09:00 ET fire died before writing; re-measured today "
                                  "(2026-11-0x) the path is still absent")
        digest[0] = digest[0].replace(
            "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
            "the 09:00 ET fire died before writing; re-measured today (2026-11-0x) the path "
            "is still absent")
    rc, detail = hygiene(placeholder_date)
    record(rc != 0 and "D12" in detail,
           "a placeholder date in the published detail is caught", detail)

    # --- D13: the published detail is an excerpt of the record -------------------
    def paraphrase(s, digest):
        s["gaps"][0]["detail"] = "the 09:00 ET fire died with a platform 500 before writing"
        digest[0] = digest[0].replace(
            "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
            "the fire died with a platform 500 before writing")
    rc, detail = hygiene(paraphrase)
    record(rc != 0 and "D13" in detail,
           "a published detail that PARAPHRASES the record instead of quoting it is caught",
           detail)

    # --- D14/D15: the reply is machine-read -------------------------------------
    def prose_opener(s, digest):
        digest[0] = "Audit complete. Three findings.\n" + digest[0]
    rc, detail = hygiene(prose_opener)
    record(rc != 0 and ("D14" in detail or "D15" in detail),
           "a prose opener before the summary line is caught", detail)

    def prose_trailer(s, digest):
        digest[0] = digest[0].rstrip("\n") + "\nHope this helps!\n"
    rc, detail = hygiene(prose_trailer)
    record(rc != 0 and "D14" in detail,
           "a prose line after the errors line is caught", detail)

    # --- C22: the status file holds the account --------------------------------
    def no_status_detail(s, digest):
        del s["gaps"][0]["detail"]
    rc, detail = hygiene(no_status_detail)
    record(rc != 0 and ("C22" in detail or "C03" in detail),
           "a status gap with no detail is caught", detail)

    def empty_status_detail(s, digest):
        s["gaps"][0]["detail"] = "   "
    rc, detail = hygiene(empty_status_detail)
    record(rc != 0 and "C22" in detail,
           "a status gap with a blank detail is caught", detail)

    # --- the checks are SKIPPED when the procedure does not teach them ----------
    # A gate that inspects zero files must SAY SO. The 2026-12-18 audit ran against a
    # procedure that predates these rules, so the gate must not fail it for breaking
    # them - and it must not report "clean" as if it had checked them either.
    stale_proc = tmp / "procedure-stale.md"
    stale_proc.write_text(proc_text.replace("AUDITOR-REPLY-HYGIENE-V1\n", "", 1)
                          .replace("PROCEDURE_VERSION: 2026-12-20.1",
                                   "PROCEDURE_VERSION: 2026-11-22.1", 1),
                          encoding="utf-8")
    st = copy.deepcopy(STATUS)
    st["gaps"][0]["detail"] = "x" * 900
    dg = [DIGEST.replace(
        "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
        "y" * 900)]
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS),
                              procedure=str(stale_proc))
    record(rc == 0, "a stale procedure (which does not teach the hygiene rules) is SKIPPED, "
                     "not failed", detail)

    rc2, detail2 = run_checker(tmp, copy.deepcopy(STATUS), DIGEST,
                               tasks=copy.deepcopy(TASKS), procedure=str(stale_proc))
    record(rc2 == 0, "the hygiene checks do not fire against a stale procedure", detail2)

    # --- 2c-2. the skip paths, and a CORRECT audit that passes -------------------
    # A stale CONTRACT means the rules do not exist yet: skip, loudly, never fail.
    contract = json.loads((ROOT / "tools" / "auditor-contract.json").read_text(encoding="utf-8"))
    old_contract = copy.deepcopy(contract)
    old_contract.pop("reply_hygiene", None)
    old_contract["contract_version"] = "auditor-contract-v3"
    cpath = tmp / "contract-old.json"
    cpath.write_text(json.dumps(old_contract, indent=1), encoding="utf-8")
    st = copy.deepcopy(STATUS)
    st["gaps"][0]["detail"] = "x" * 900
    dg = [DIGEST.replace(
        "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
        "y" * 900)]
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS), procedure=str(pproc),
                              contract=str(cpath))
    record(rc == 0, "a contract that predates the hygiene rules SKIPS them, not fails", detail)

    # and the SKIP must be VISIBLE - a check that inspects zero files must say so
    p = subprocess.run([sys.executable, str(CK), "--status", str(tmp / "status.json"),
                        "--reply", str(tmp / "digest.txt"), "--contract", str(cpath),
                        "--procedure", str(pproc)], capture_output=True, text=True)
    record("NOT RUN" in p.stdout,
           "the skipped hygiene checks are announced on stdout, not silently reported clean",
           p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "")

    # a CORRECT audit passes: a short detail that IS a verbatim excerpt of the record
    st = copy.deepcopy(STATUS)
    dg = copy.deepcopy(DIGEST)
    st["gaps"][0]["detail"] = ("the 09:00 ET fire died with a platform 500 before writing; "
                               "rebuilt 2026-11-03 03:21 ET from the archival sources")
    dg = dg.replace(
        "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
        "the 09:00 ET fire died with a platform 500 before writing")
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS), procedure=str(pproc))
    record(rc == 0, "a correctly-shaped audit (a short excerpt of the record) passes the gate",
           detail)

    # and one that carries a MEASURED timestamp passes - the rule is about placeholders,
    # not about times
    st = copy.deepcopy(STATUS)
    dg = copy.deepcopy(DIGEST)
    st["gaps"][0]["detail"] = ("the 09:00 ET fire died with a platform 500 before writing; "
                               "re-measured today (2026-11-04 07:23 ET) the path is still absent")
    dg = dg.replace(
        "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET",
        "the 09:00 ET fire died with a platform 500 before writing")
    rc, detail = run_checker(tmp, st, dg, tasks=copy.deepcopy(TASKS), procedure=str(pproc))
    record(rc == 0, "a measured timestamp in the evidence is not a placeholder", detail)

    # --- P05: the procedure's inline hygiene copy must agree with the contract ----
    # The procedure carries an inline copy of the hygiene rules, like it does of the
    # cause vocabulary: it is what the routine reads when the contract fetch fails. A
    # procedure that teaches 480 characters while the contract enforces 800 is a
    # contract the routine cannot satisfy without being told why it failed.
    broken_hyg = tmp / "procedure-hygiene-broken.md"
    broken_hyg.write_text(proc_text.replace("detail_max_chars=480",
                                            "detail_max_chars=800", 1),
                          encoding="utf-8")
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              procedure=str(broken_hyg))
    record(rc != 0 and "P05" in detail,
           "a drifted inline reply-hygiene copy in the procedure is caught", detail)

    no_hyg = tmp / "procedure-no-hygiene.md"
    no_hyg.write_text(re.sub(r"<!-- AUDITOR-CONTRACT-HYGIENE\n.*?\n-->\n", "",
                              proc_text, flags=re.S), encoding="utf-8")
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST, tasks=copy.deepcopy(TASKS),
                              procedure=str(no_hyg))
    record(rc != 0 and "P05" in detail,
           "a procedure with no inline reply-hygiene copy is caught", detail)

    # --- 3. the roster self-check must catch the bug it was written for ----------
    tasks_path = tmp / "tasks.json"
    tasks_path.write_text(json.dumps(TASKS), encoding="utf-8")

    # With #26b in the real ground truth the check is clean.
    p = subprocess.run([sys.executable, str(RC), "--tasks", str(tasks_path),
                        "--ground-truth", str(GT)], capture_output=True, text=True)
    record(p.returncode == 0, "with #26b in the ground truth the roster check is clean",
           p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "")

    # Take #26b OUT of the ground truth - the state of the world on 2026-11-03 -
    # and the check must catch it, by name and by task id.
    gt = json.loads(GT.read_text(encoding="utf-8"))
    gt["routines"].pop("26b-agentic-pre-market-brief-refresh-0920.md", None)
    gt_path = tmp / "ground-truth-without-26b.json"
    gt_path.write_text(json.dumps(gt, indent=1), encoding="utf-8")
    p = subprocess.run([sys.executable, str(RC), "--tasks", str(tasks_path),
                        "--ground-truth", str(gt_path)], capture_output=True, text=True)
    caught = (p.returncode == 1
              and "26b-agentic-pre-market-brief-refresh-0920.md" in p.stdout
              and "459637559267655" in p.stdout)
    record(caught, "the roster check catches #26b when it is missing from the ground truth",
           p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "")

    # The audit that DID see the gap passes the gate.
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS_ROSTER_GAP), DIGEST_ROSTER_GAP,
                              tasks=copy.deepcopy(TASKS), ground_truth=gt_path)
    record(rc == 0, "an audit that names the live-but-unrostered routine passes the gate",
           detail)

    # The same audit with the roster gap NOT named must fail.
    digest = [DIGEST_ROSTER_GAP.replace(
        "roster_gap: 26b-agentic-pre-market-brief-refresh-0920.md (task 459637559267655) "
        "is live but not in schedule-ground-truth.json\n", "")]
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS_ROSTER_GAP), digest,
                              tasks=copy.deepcopy(TASKS), ground_truth=gt_path)
    record(rc != 0, "the gate fails when a live-but-unrostered routine is not named", detail)

    # And the same audit against the CLEAN ground truth must also fail: the status
    # file claims a roster gap the live fleet does not have.
    rc, detail = run_checker(tmp, copy.deepcopy(STATUS_ROSTER_GAP), DIGEST_ROSTER_GAP,
                              tasks=copy.deepcopy(TASKS))
    record(rc != 0, "the gate fails when the status file claims a roster gap that is not real",
           detail)

    # --- 4. the deployed surfaces must still agree with the contract ------------
    # The PROMPT owns the reply format; the PROCEDURE file (fetched at run time)
    # owns the method and carries the inline fallback copy of the contract.
    prompt = ROOT / "cloud-prompts" / "cron-prompts" / "90-delivery-auditor.md"
    procedure = ROOT / "cloud-prompts" / "_shared" / "auditor-procedure.md"
    if prompt.exists() and procedure.exists():
        ptext = prompt.read_text(encoding="utf-8")
        proc_text = procedure.read_text(encoding="utf-8")
        p2 = tmp / "prompt.md"
        p2.write_text(ptext, encoding="utf-8")
        pr2 = tmp / "procedure.md"
        pr2.write_text(proc_text, encoding="utf-8")
        rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST,
                                 tasks=copy.deepcopy(TASKS), prompt=str(p2),
                                 procedure=str(pr2))
        record(rc == 0, "the deployed prompt and procedure agree with the contract", detail)

        # anchor on the inline contract block itself (a bare line), not on the first
        # mention of the token anywhere in the prose
        # anchor on the inline causes LINE itself, so the test survives the vocabulary
        # growing (connection_error was added to it on 2026-11-13)
        broken = re.sub(r"\nplatform_500(\s|\n)", r"\nplatform_500X\1", proc_text, count=1)
        p3 = tmp / "procedure-broken.md"
        p3.write_text(broken, encoding="utf-8")
        rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST,
                                 tasks=copy.deepcopy(TASKS), prompt=str(p2),
                                 procedure=str(p3))
        record(rc != 0, "a drifted inline contract copy in the procedure is caught", detail)

        broken_prompt = ptext.replace("audit: <AUDIT_DATE> due=<n> delivered=<n> missing=<n>",
                                       "audit: <AUDIT_DATE> due=<n> delivered=<n> missing=<x>")
        p4 = tmp / "prompt-broken.md"
        p4.write_text(broken_prompt, encoding="utf-8")
        rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST,
                                 tasks=copy.deepcopy(TASKS), prompt=str(p4),
                                 procedure=str(pr2))
        record(rc != 0, "a reply template that drifted in the prompt is caught", detail)

        no_marker = proc_text.replace("AUDITOR_PROCEDURE_V1\n", "", 1)
        p5 = tmp / "procedure-nomarker.md"
        p5.write_text(no_marker, encoding="utf-8")
        rc, detail = run_checker(tmp, copy.deepcopy(STATUS), DIGEST,
                                 tasks=copy.deepcopy(TASKS), prompt=str(p2),
                                 procedure=str(p5))
        record(rc != 0, "a procedure file with no capability marker is caught", detail)
    else:
        record(False, "the deployed prompt and the procedure file both exist",
               f"{prompt} / {procedure}")

    print("-" * 78)
    failures = 0
    for status, name, detail in RESULTS:
        print(f"  {status}  {name}")
        if detail:
            print(f"        {detail[:160]}")
        if status == FAIL:
            failures += 1
    print("-" * 78)
    print(f"  {len(RESULTS) - failures}/{len(RESULTS)} checks behaved correctly")
    if failures:
        print(f"  RESULT: {failures} problem(s)")
        return 1
    print("  RESULT: the contract is satisfiable and every breach is caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
