#!/usr/bin/env python3
"""
test_bonde_v7_fields.py — the v7 fields: the stop variants and the 5-day-low window.

WHY THIS FILE EXISTS
--------------------
v7 (2026-12-18) published two things that the contract now depends on:

  * the STOP VARIANTS (`stop_uncapped`, `stop_cap35`) beside the headline `stop`, and
  * the 5-day-low WINDOW (`low_4_prev`, `low_5_prev`, `f1_window_source`) read off one series.

The checker verifies that an ARTIFACT agrees with itself. These tests verify that the ENGINE
produces the right numbers in the first place, including the four stop cases and the
degenerate-body case that used to delete a name's only meaningful level.

USAGE
    python3 tools/test_bonde_v7_fields.py

Exit 0 = all tests pass; 1 = at least one failure (each is printed).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import reversal_bullish as rb          # noqa: E402

FAILS = []
CHECKS = [0]


def ok(msg):
    CHECKS[0] += 1
    print(f"  ok   {msg}")


def bad(msg):
    CHECKS[0] += 1
    FAILS.append(msg)
    print(f"  FAIL {msg}")


def bar(open_, high, low, close):
    return {"open": open_, "high": high, "low": low, "close": close, "volume": 1_000_000}


def test_stop_variants():
    print("[stop_profile] the headline stop and its two variants")
    # 1. a normal body low, well inside the cap
    p = rb.stop_profile(rb.candle_metrics(bar(99.0, 101.0, 98.0, 100.0)), 100.0)
    if p["stop_class"] != "BODY_LOW":
        bad(f"expected BODY_LOW, got {p['stop_class']}")
    else:
        ok("a body low inside the cap is BODY_LOW")
    if abs(p["stop_uncapped"] - 99.0) > 0.011:
        bad(f"stop_uncapped {p['stop_uncapped']} != the body low 99.00")
    else:
        ok("stop_uncapped is the body low")
    if abs(p["stop_cap35"] - max(99.0, 100.0 * 0.965)) > 0.011:
        bad(f"stop_cap35 {p['stop_cap35']} is not MAX(uncapped, entry-3.5%)")
    else:
        ok(f"stop_cap35 is MAX(stop_uncapped, entry-3.5%) = {p['stop_cap35']} "
           f"(the 3.5% cap does not bind on a 1% body low)")

    # 2. a body low beyond the 2.5% cap: the headline stop is capped, the variant is not
    p = rb.stop_profile(rb.candle_metrics(bar(90.0, 96.0, 89.0, 95.0)), 95.0)
    if p["stop_class"] != "CAPPED":
        bad(f"expected CAPPED, got {p['stop_class']}")
    else:
        ok("a body low beyond the cap is CAPPED")
    if abs(p["stop_uncapped"] - 90.0) > 0.011:
        bad(f"stop_uncapped {p['stop_uncapped']} != the body low 90.00")
    else:
        ok("stop_uncapped is the UNCAPPED body low, not the capped stop")
    if abs(p["stop_cap35"] - 95.0 * 0.965) > 0.011:
        bad(f"stop_cap35 {p['stop_cap35']} != entry-3.5% (a cap TIGHTENS the stop)")
    else:
        ok(f"stop_cap35 is the 3.5% level {p['stop_cap35']}")

    # 3. a DEGENERATE body low (it sits on the entry): the meaningful level is the bar low
    p = rb.stop_profile(rb.candle_metrics(bar(100.0, 101.0, 96.0, 100.02)), 100.0)
    if p["body_stop_degenerate"] != "yes":
        bad("the degenerate body low was not detected")
    else:
        ok("a body low on the entry is degenerate")
    if abs(p["stop_uncapped"] - 96.0) > 0.011:
        bad(f"stop_uncapped {p['stop_uncapped']} != the bar low 96.00")
    else:
        ok("on a degenerate body the uncapped variant is the BAR low")

    # 4. degenerate AND the shadow is out of reach: NO_LEGAL_STOP, but the variants still travel
    p = rb.stop_profile(rb.candle_metrics(bar(100.0, 101.0, 93.0, 100.02)), 100.0)
    if p["stop_class"] != "NO_LEGAL_STOP":
        bad(f"expected NO_LEGAL_STOP, got {p['stop_class']}")
    else:
        ok("a degenerate body with an unreachable shadow is NO_LEGAL_STOP")
    if abs(p["stop_uncapped"] - 93.0) > 0.011:
        bad(f"stop_uncapped {p['stop_uncapped']} != the bar low 93.00")
    else:
        ok("even a NO_LEGAL_STOP row carries the bar low as its uncapped variant")


def test_window_fields():
    print("[history_metrics] the 5-day-low window is published unambiguously")
    bars = []
    for i in range(30):
        bars.append({"date": f"2026-11-{i + 1:02d}", "open": 10.0, "high": 11.0,
                     "low": 10.0 - (i % 3) * 0.1, "close": 10.2, "volume": 1_000_000})
    h = rb.history_metrics(bars)
    if h is None:
        bad("history_metrics returned None for a 30-bar series")
        return
    l4, l5 = h["low_4_prev"], h["low_5_prev"]
    if l4 is None or l5 is None:
        bad("the window fields are missing")
        return
    if l4 < l5 - 1e-9:
        bad(f"low_4_prev {l4} is below the five-session minimum {l5}")
    else:
        ok(f"the window is published consistently (low_4_prev {l4} >= low_5_prev {l5})")
    if h["close_1d_ago"] != bars[-1]["close"]:
        bad("close_1d_ago is not yesterday's close")
    else:
        ok("close_1d_ago is the prior session's close (the seam reference)")


def test_seam():
    print("[series_seam_ok] the two series must agree on the prior close")
    if not rb.series_seam_ok(100.00, 100.00):
        bad("identical prior closes were rejected")
    else:
        ok("identical prior closes agree")
    if not rb.series_seam_ok(100.10, 100.00):
        bad("a 0.1% difference was rejected")
    else:
        ok("a 0.1% difference is inside the 0.4% tolerance")
    if rb.series_seam_ok(103.50, 100.00):
        bad("a 3.5% difference was accepted")
    else:
        ok("a 3.5% difference (a corporate action or a stale print) is REJECTED")
    if rb.series_seam_ok(None, 100.00) or rb.series_seam_ok(100.00, None):
        bad("a missing close was accepted")
    else:
        ok("a missing close is rejected, not silently passed")


def main():
    test_stop_variants()
    test_window_fields()
    test_seam()
    print()
    if FAILS:
        print(f"FAILED - {len(FAILS)} of {CHECKS[0]} checks failed:")
        for f in FAILS:
            print(f"  - {f}")
        return 1
    print(f"OK - [{CHECKS[0]}] checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())