#!/usr/bin/env python3
"""
test_schedule_drift_disabled.py - the drift guard reports a routine the scheduler switched OFF.

THE DEFECT. On 2026-12-24 cron #17 flipped to `enabled: false`, `next_run: 0` with its
schedule and timezone intact. schedule-drift.py compared schedule and timezone only, so
#91's 2026-12-25 and 2026-12-26 runs reported the fleet as matching while #17 had stopped.
`check_disabled()` now reports it. Each case is also run against an implementation that
never reports, so the file cannot pass vacuously.

Run:  python3 -B tools/test_schedule_drift_disabled.py
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("schedule_drift", os.path.join(HERE, "schedule-drift.py"))
SD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SD)

EXPECTED = {
    "17-us-stocks-in-play.md": {"schedule": "50 9,15 * * 1-5", "timezone": "America/New_York"},
    "17b-us-stocks-in-play-settlement.md": {"schedule": "10 17 * * 1-5", "timezone": "America/New_York"},
    "99-parked.md": {"schedule": "0 9 * * 1", "timezone": "America/New_York", "enabled": False},
}
TASKS = [
    {"task_id": "457954144674016", "cron_name": "17-us-stocks-in-play.md", "enabled": False,
     "next_run": 0, "run_count": 75, "schedule": "50 9,15 * * 1-5", "timezone": "America/New_York"},
    {"task_id": "470004422656102", "cron_name": "17b-us-stocks-in-play-settlement.md", "enabled": True,
     "next_run": 1798495800000, "run_count": 50},
    {"task_id": "1", "cron_name": "99-parked.md", "enabled": False, "next_run": 0},
    {"task_id": "2", "cron_name": "@reminder.md", "enabled": False},
    {"task_id": "3", "cron_name": "17-us-stocks-in-play%2Ecopy.md", "enabled": "false"},
]

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))


def cases(fn):
    out = fn(TASKS, EXPECTED)
    names = [x["cron_name"] for x in out]
    return [
        ("a routine switched off by the scheduler is reported", "17-us-stocks-in-play.md" in names),
        ("an enabled routine is not reported", "17b-us-stocks-in-play-settlement.md" not in names),
        ("a ground-truth pause (enabled: false) is not a finding", "99-parked.md" not in names),
        ("a task outside the ground truth is ignored", "@reminder.md" not in names),
        ("the report carries the task id and next_run",
         any(x.get("task_id") == "457954144674016" and x.get("next_run") == 0 for x in out)),
    ]


def main():
    print("schedule-drift: check_disabled")
    for name, ok in cases(SD.check_disabled):
        record(name, ok)
    caught = sum(1 for _, ok in cases(lambda t, e: []) if not ok)
    record("the cases catch a guard that never reports a disabled routine", caught >= 2,
           f"{caught} case(s) fail against it")
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} cases behaved as required")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
