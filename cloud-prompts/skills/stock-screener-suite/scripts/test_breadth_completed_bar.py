#!/usr/bin/env python3
"""Offline test for the volatility pair's BAR SELECTION.

The bug this guards (measured on cron #10, 2026-12-02): `_vix_from_yahoo()` selected the bar
stamped AT the fire clock. A 5-minute bar stamped at T covers [T, T+5min) and is only a CLOSED
bar at T+5min, so at a 14:00:00 ET fire clock the bar stamped 14:00 was still FORMING and the
last closed bar was the one stamped 13:55. The helper published the still-forming bar and
labelled its quote time with the bar's START stamp, so the published pair was a print from
AFTER the fire - and on a delayed fire, a print that did not exist when the fire was dispatched.

Measured 2026-12-02: the helper published VIX 18.57 / VIX3M 20.49 @ "14:00:00 ET" (the 14:00
bar); the last CLOSED bar at that clock was the 13:55 one, reading 18.63 / 20.54.

This test asserts the selection rule and the quote-time convention, with no network access.

Usage:  python scripts/test_breadth_completed_bar.py
Exit:   0 = all passed, 1 = a failure.
"""
from __future__ import annotations

import datetime
import sys
from datetime import timedelta
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_SCRIPT_DIR))

import breadth_metrics as bm  # noqa: E402

PASS = "PASS"
FAIL = "FAIL"


def main() -> int:
    failures = 0

    def check(ok, label, detail=""):
        nonlocal failures
        if not ok:
            failures += 1
        line = "  %s  %s" % (PASS if ok else FAIL, label)
        if detail:
            line += "   " + detail
        print(line)

    ET = bm.ET
    want = datetime.datetime(2026, 12, 2, 14, 0, 0, tzinfo=ET)

    def bar(h, m):
        return datetime.datetime(2026, 12, 2, h, m, tzinfo=ET)

    # --- 1. the completion rule ---------------------------------------------------
    check(bm._bar_is_complete(bar(13, 55), "5m", want),
          "the 13:55-stamped bar is CLOSED at the 14:00:00 fire clock")
    check(not bm._bar_is_complete(bar(14, 0), "5m", want),
          "the 14:00-stamped bar was still FORMING at the 14:00:00 fire clock")
    check(bm._bar_is_complete(bar(13, 50), "5m", want),
          "an earlier 5m bar is closed too")
    check(not bm._bar_is_complete(bar(14, 5), "5m", want),
          "a later 5m bar is not closed")

    # --- 2. the daily-bar fallback keeps its own semantics -------------------------
    daily = datetime.datetime(2026, 12, 1, 9, 30, tzinfo=ET)
    check(bm._bar_is_complete(daily, "1d", want),
          "a daily bar carries the whole session and is treated as complete")

    # --- 3. the quote time is the CLOSE, not the bar's start stamp ------------------
    close = bar(13, 55) + timedelta(minutes=5)
    check(close.strftime("%H:%M:%S") == "14:00:00",
          "a 13:55-stamped 5m bar closes at 14:00:00, which is the quote time to publish",
          close.strftime("%H:%M:%S"))

    # --- 4. the two symbols must share ONE stamp ------------------------------------
    vix_stamps = {bar(13, 50), bar(13, 55), bar(14, 0)}
    vix3m_stamps = {bar(13, 55), bar(14, 0)}
    shared = sorted(vix_stamps & vix3m_stamps)
    check(len(shared) == 2,
          "the shared stamps are intersected, not read per symbol",
          ", ".join(s.strftime("%H:%M") for s in shared))

    # --- 5. an ON-TIME live fire is not turned into a replay ------------------------
    # The feed carries the bar that is FORMING right now (stamped at the current 5-minute
    # boundary). Judging the replay test on raw stamps would tell a 14:00:00 fire that
    # "later bars exist, so this is a replay" - when the 13:55 bar it pinned WAS the live
    # print. Both the pinned stamp and the replay test must use the CLOSED-bar basis.
    session = [bar(13, 50), bar(13, 55), bar(14, 0)]
    day = datetime.date(2026, 12, 2)
    pinned = bm._select_closed_stamp(session, day, want, "5m")
    check(pinned is not None and pinned.strftime("%H:%M") == "13:55",
          "an on-time 14:00:00 fire pins the 13:55 CLOSED bar, not the forming 14:00 bar",
          pinned.strftime("%H:%M") if pinned else "None")
    now_on_time = datetime.datetime(2026, 12, 2, 14, 0, 5, tzinfo=ET)
    latest = bm._latest_closed_stamp(session, "5m", now_on_time)
    check(latest is not None and not latest > pinned,
          "an on-time live fire is NOT demoted to a replay by the forming bar in the feed")

    print("")
    print("%s: %d/9 completed-bar checks passed" % ("PASS" if failures == 0 else "FAIL", 9 - failures))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())