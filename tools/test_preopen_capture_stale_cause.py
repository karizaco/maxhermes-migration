#!/usr/bin/env python3
"""
test_preopen_capture_stale_cause.py - a declined capture names WHY the anchor is stale.

THE DEFECT. The 09:50 checkpoints of 2026-12-23 and 2026-12-24 were stalled by the
platform and ran at 21:48 and 20:59 ET. The anchor guard found a stale anchor and a frozen
roll probe - correctly - and wrote a marker that said "the market is closed" about two
TRADING days. `stale_anchor_cause()` now separates the four states, and `build()` puts the
cause into the reason and into `closed_cause`.

Each case is checked to FAIL against a stub that always answers "closed", so the file
cannot pass vacuously (the house rule: a test that cannot fail is a failure).

Run:  python3 -B tools/test_preopen_capture_stale_cause.py
"""

import datetime
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cloud-prompts", "_shared"))

import preopen_capture as pc  # noqa: E402

ET = pc._et()
RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))


def at(y, m, d, hh, mm):
    return datetime.datetime(y, m, d, hh, mm, tzinfo=ET)


CASES = [
    # (label, session_date, now, expected cause, substring the phrase must carry)
    ("a 09:50 fire that ran at 21:48 ET on a trading day is a late fire, not a closure",
     "2026-12-23", at(2026, 12, 23, 21, 48), "after_close", "after the 2026-12-23 16:00 ET close"),
    ("Christmas Eve after 13:00 is after the EARLY close",
     "2026-12-24", at(2026, 12, 24, 20, 59), "after_close", "13:00 ET close"),
    ("a replay on the next morning is still after that session's close",
     "2026-12-23", at(2026, 12, 24, 8, 0), "after_close", "after the 2026-12-23"),
    ("Thanksgiving is a holiday",
     "2026-11-26", at(2026, 11, 26, 8, 30), "holiday", "US market holiday 2026-11-26"),
    ("a Saturday is a weekend",
     "2026-12-26", at(2026, 12, 26, 9, 50), "weekend", "weekend"),
    ("a trading day before the close is UNKNOWN, never 'closed'",
     "2026-12-23", at(2026, 12, 23, 9, 50), "unknown", "unknown"),
    ("Christmas Eve at 12:30 is still before the early close",
     "2026-12-24", at(2026, 12, 24, 12, 30), "unknown", "unknown"),
]


def main():
    print("stale_anchor_cause: the four states")
    for label, day, now, want, phrase in CASES:
        cause, text = pc.stale_anchor_cause(day, now)
        record(label, cause == want and phrase in text, f"{cause}: {text[:90]}")

    # Teeth: the same cases against a stub that calls every stale anchor "closed". The
    # after_close and unknown cases must catch it - if none did, the table above would
    # be unable to detect the very defect it exists for.
    real = pc.stale_anchor_cause
    pc.stale_anchor_cause = lambda d, now=None: ("holiday", "the market is closed")
    caught = sum(1 for _, day, now, want, phrase in CASES
                 if pc.stale_anchor_cause(day, now)[0] != want)
    pc.stale_anchor_cause = real
    record("the table catches an always-'closed' implementation", caught >= 4,
           f"{caught} of {len(CASES)} cases caught it")

    failed = [r for r in RESULTS if not r[1]]
    print()
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} cases behaved as required")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
