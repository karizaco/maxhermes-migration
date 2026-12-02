#!/usr/bin/env python3
"""
gap_fundamentals.py - the arithmetic behind "is this gap worth what it says it is".

WHY THIS FILE EXISTS
--------------------
Measured 2026-12-02, cron #08's pre-market gapper: GTLB gapped +26.9% on a Q3 FY27
beat-and-raise and gave back 87% of the gap within the first hour. Six routines across
the fleet published it as a live setup - the 08:30 brief's lead cluster, the 09:20
refresh's "one setup", the 09:50 board's Tier A name.

Every one of them was right about the facts it measured and wrong about the one
question that decides the trade: **how big was the gap compared with the change in the
fundamentals that caused it?**

  * the gap was +26.9%;
  * the FY27 revenue guidance raise was +2.30% ($1,131M -> $1,157M midpoint);
  * so the gap was 11.7x the size of the fundamental change it was pricing.

A gap 11.7x the guidance raise is not a repricing of cash flows - it is a re-rating,
and re-ratings are what fade. Nothing in the fleet computed that ratio, because every
routine measured the gap from a different angle (size, tape, catalyst, theme, path) and
none of them compared the gap to the NEWS.

WHAT THIS FILE OWNS
-------------------
The arithmetic and the bands, ONCE, so six routines cannot drift:

  * guidance_delta_pct()      - the % change in a guided metric
  * gap_to_raise_ratio()      - |gap| / |guidance raise|, with the denominator NAMED
  * REFRAME_RATIO             - the band at which the gap is a re-rating, not a repricing
  * margin_direction()        - up / flat / down on a guided or reported margin
  * beat_quality()            - how much of a beat was TIMING rather than demand
  * gap_given_back_pct()      - the CONTINUOUS fade measure beside the binary verdict
  * FADE_NOTICE_PCT           - the band at which a "held" verdict is fading in progress

Everything here is ADDITIVE. A routine publishes these numbers NEXT TO the name it
already publishes; no routine drops a name because of them. A 12x ratio is a WARNING
the reader acts on, not a filter that hides the ticker.

MEASURED GROUND TRUTH (2026-12-02, GitLab Q3 FY27)
----------------------------------------------------
  prior FY27 revenue guide midpoint   $1,131M   (Q2 FY27 release, 2026-09-01)
  new   FY27 revenue guide midpoint   $1,157M   (Q3 FY27 release, 2026-12-01)
    -> revenue raise +2.30%
  prior FY27 adj EPS midpoint         $0.86     -> new $0.905, +5.23%
  the gap                               +26.93%
    -> 11.7x the revenue raise, 5.1x the EPS raise
  at the 09:50 open slot: open +22.66% -> +14.33%, i.e. 36.8% of the gap given back
    while the binary verdict still read "held"

USAGE
    python3 gap_fundamentals.py selftest

EXIT CODES
    0 = the selftest passed
    1 = the selftest failed
"""

# ---- THE BANDS (one definition; every routine quotes these) ------------------
# The band at which a gap is a RE-RATING of the story rather than a repricing of
# cash flows. Above it the gap is being paid for by a change in what the business is
# believed to be worth, and that is what fades.
#
# Measured: GTLB's gap was 11.7x its revenue raise and 5.1x its EPS raise. Both sit
# above this band, and both are the number that says "this is a re-rating".
REFRAME_RATIO = 5.0

# The band at which a gap that still reads "held" is FADING IN PROGRESS. The binary
# verdict asks "did half survive?"; this asks "how much is gone?". At 09:50 on
# 2026-12-02 GTLB had given back 36.8% while still scoring "held".
FADE_NOTICE_PCT = 25.0

# The band that separates a flat margin from a rising or falling one, in percent.
MARGIN_FLAT_PCT = 1.0

GAP_FUNDAMENTALS_V1 = "GAP_FUNDAMENTALS_V1"


def _num(v):
    """A float, or None. Never returns 0 for a missing value."""
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip().replace("%", "").replace(",", "").replace("$", "")
        if not v or v in ("-", "—", "n/a", "N/A"):
            return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def guidance_delta_pct(prior_mid, new_mid):
    """The % change in a guided metric, from its two midpoints.

    Returns None when either midpoint is missing or the prior is zero - a % change
    off a zero base is not a number, and publishing one would be a fabrication.
    """
    p, n = _num(prior_mid), _num(new_mid)
    if p is None or n is None or p == 0:
        return None
    return (n - p) / abs(p) * 100.0


def gap_to_raise_ratio(gap_pct, revenue_delta_pct=None, eps_delta_pct=None):
    """The gap measured against the guidance change it prices.

    Returns (ratio, denominator_label) or (None, None) when the gap or the guidance
    change is unknown. The denominator is NAMED because a ratio without one is
    meaningless: 11.7x of a revenue raise is not 11.7x of an EPS raise.

    The revenue raise is preferred - it is the top line, the one the guidance moves
    most directly. The EPS raise is the fallback, and the label says which was used.
    """
    g = _num(gap_pct)
    if g is None:
        return None, None
    rd = _num(revenue_delta_pct)
    if rd is not None and rd != 0:
        return abs(g) / abs(rd), "revenue"
    ed = _num(eps_delta_pct)
    if ed is not None and ed != 0:
        return abs(g) / abs(ed), "EPS"
    return None, None


def is_reframing(ratio):
    """True when the gap is a re-rating rather than a repricing.

    A ratio of exactly the band is NOT over it - the band is a floor for "warn", so
    the comparison is strict. ratio may be None (unknown), which is never a reframe.
    """
    r = _num(ratio)
    if r is None:
        return False
    return r > REFRAME_RATIO


def margin_direction(current, prior, flat_pct=MARGIN_FLAT_PCT):
    """up / flat / down for a margin or an operating-income figure.

    current and prior are the two numbers as reported (or guided). "flat" is a
    band of +/- flat_pct percent, not an equality: 43.4 against 43.7 is flat, and
    publishing it as "down" would be a false alarm on a rounding difference.

    Returns None when either side is unknown.
    """
    c, p = _num(current), _num(prior)
    if c is None or p is None or p == 0:
        return None
    d = (c - p) / abs(p) * 100.0
    if d > flat_pct:
        return "up"
    if d < -flat_pct:
        return "down"
    return "flat"


def beat_quality(beat_abs, timing_abs):
    """How much of a beat was TIMING rather than demand: 'timing' / 'demand' / None.

    beat_abs is the size of the beat in the metric's own units and timing_abs is
    how much of it came from a pull-forward (a revenue-recognition change, a
    deferral). At or above half, the beat is TIMING - the number was moved, not
    earned, and it does not repeat.

    Returns None when the beat is unknown or not positive.
    """
    b, t = _num(beat_abs), _num(timing_abs)
    if b is None or b <= 0:
        return None
    if t is None or t <= 0:
        return "demand"
    return "timing" if (t / b) * 100.0 >= 50.0 else "demand"


def gap_given_back_pct(open_pct, now_pct):
    """The CONTINUOUS fade measure: how much of the opening move is gone, in %.

    This sits BESIDE the binary held/faded/reverse verdict, which asks "did half
    survive?" and therefore cannot tell "holding" from "fading slowly". Measured at
    09:50 on 2026-12-02: GTLB had given back 36.8% of a +22.66% open and still scored
    "held"; twenty minutes later it was 81.6% gone.

    Returns None when either side is unknown. A REVERSED gap (the sign flipped) is
    reported as 100% given back - the whole move plus its opposite is gone.
    """
    o, n = _num(open_pct), _num(now_pct)
    if o is None or n is None or o == 0:
        return None
    if o * n < 0:
        return 100.0
    if abs(n) >= abs(o):
        return 0.0
    return (abs(o) - abs(n)) / abs(o) * 100.0


def fading_in_progress(given_back_pct, notice_pct=FADE_NOTICE_PCT):
    """True when a gap that still reads "held" is fading in progress.

    Strictly over the band, for the same reason as is_reframing.
    """
    g = _num(given_back_pct)
    if g is None:
        return False
    return g > notice_pct


def selftest():
    """Regression against the measured 2026-12-02 session and the arithmetic itself."""
    cases = []

    def check(label, got, want):
        ok = got == want
        cases.append((ok, label, got, want))
        print("  %s  %-56s got=%s want=%s" % ("PASS" if ok else "FAIL", label, got, want))

    print("gap_fundamentals selftest")

    check("revenue raise 1131 -> 1157", round(guidance_delta_pct(1131, 1157), 2), 2.30)
    check("EPS raise 0.86 -> 0.905", round(guidance_delta_pct(0.86, 0.905), 2), 5.23)
    check("a zero prior base has no % change", guidance_delta_pct(0, 1157), None)
    check("a missing prior has no % change", guidance_delta_pct(None, 1157), None)
    check("a guidance CUT is negative", round(guidance_delta_pct(1157, 1131), 2), -2.25)

    r, d = gap_to_raise_ratio(26.93, revenue_delta_pct=2.30)
    check("GTLB gap vs its revenue raise", round(r, 1), 11.7)
    check("  and the denominator is named", d, "revenue")
    r2, d2 = gap_to_raise_ratio(26.93, eps_delta_pct=5.23)
    check("GTLB gap vs its EPS raise", round(r2, 1), 5.1)
    check("  and the denominator is named", d2, "EPS")
    check("the revenue raise is preferred",
          gap_to_raise_ratio(26.93, revenue_delta_pct=2.30, eps_delta_pct=5.23)[1], "revenue")
    check("no guidance change means no ratio", gap_to_raise_ratio(26.93), (None, None))
    check("a gap with no guidance change is not a reframe",
          is_reframing(gap_to_raise_ratio(26.93)[0]), False)
    check("GTLB's ratio IS a reframe", is_reframing(r), True)
    check("a 5.0x ratio is at the band, not over it", is_reframing(5.0), False)
    check("a 5.1x ratio is over the band", is_reframing(5.1), True)
    check("an unknown ratio is never a reframe", is_reframing(None), False)

    check("nonGAAP op income 43.4 vs 43.7 is flat", margin_direction(43.4, 43.7), "flat")
    check("gross margin 85 vs 89 is down", margin_direction(85, 89), "down")
    check("gross margin 89 vs 85 is up", margin_direction(89, 85), "up")
    check("an unknown margin is not a direction", margin_direction(None, 89), None)

    check("a beat of 11.6 with 6.0 of timing is timing", beat_quality(11.6, 6.0), "timing")
    check("a beat of 11.6 with 1.0 of timing is demand", beat_quality(11.6, 1.0), "demand")
    check("a beat with no timing is demand", beat_quality(11.6, 0), "demand")
    check("no beat means no quality", beat_quality(None, 6.0), None)

    check("GTLB at 09:50 had given back 36.8%",
          round(gap_given_back_pct(22.66, 14.33), 1), 36.8)
    check("GTLB at 10:24 had given back 81.6%",
          round(gap_given_back_pct(22.66, 4.16), 1), 81.6)
    check("a gap that gave back 2.9% reads 2.9%",
          round(gap_given_back_pct(22.66, 22.0), 1), 2.9)
    check("a gap that GREW has given back 0%", gap_given_back_pct(22.66, 25.0), 0.0)
    check("a reversed gap is 100% gone", gap_given_back_pct(22.66, -1.0), 100.0)
    check("an unknown open means no give-back", gap_given_back_pct(None, 14.33), None)
    check("36.8% given back is fading in progress",
          fading_in_progress(gap_given_back_pct(22.66, 14.33)), True)
    check("a gap that is intact is not",
          fading_in_progress(gap_given_back_pct(22.66, 22.0)), False)
    check("25.0% is at the band, not over it", fading_in_progress(25.0), False)

    failed = [c for c in cases if not c[0]]
    print("\n%d/%d checks passed" % (len(cases) - len(failed), len(cases)))
    return 1 if failed else 0


if __name__ == "__main__":
    import sys
    sys.exit(selftest())
