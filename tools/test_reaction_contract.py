#!/usr/bin/env python3
"""
test_reaction_contract.py — regression test for cron #15's pipeline + artifact.

Three parts:

  A. PIPELINE BEHAVIOUR (the fixes)
     A1 the pre-market window is 04:00-09:30 ET on a WINTER date (EST)
     A2 the pre-market window is 04:00-09:30 ET on a SUMMER date (EDT)
     A3 the base close is the IMMEDIATELY prior session's close, not the
        prior-prior one - with the exact bar fixtures that broke the
        2026-11-03 US rows and the 2026-11-04 ASX rows
     A4 a 09:00-09:29 ET print is INSIDE the window (the old hour-based filter
        dropped the last 30 minutes of the pre-market)

  B. THE CHECKER ACCEPTS A CONFORMING ARTIFACT
     A synthetic artifact that follows the contract must pass.

  C. FAULT INJECTION — THE CHECKER MUST BITE
     Each mutation must make the checker FAIL. A mutation that does not change
     the text is itself a failure (a no-op mutation silently "passes" and
     reports a false NOT CAUGHT).

The pipeline code under test is loaded from the SHIPPED scanner file by
executing the side-effect-free region between its PURE-HELPERS markers, so
this test can never trigger the scanner's self-heal (which would overwrite the
file under test) and never tests a copy of the code.

Offline and dependency-free: the Cloud sandbox has no PyPI access.

Usage:  python3 tools/test_reaction_contract.py
Exit:   0 = all checks passed, 1 = a check failed.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CHECKER = os.path.join(HERE, "check_reaction_artifact.py")

FAILURES = []
PASSED = []


def ok(name):
    PASSED.append(name)
    print(f"  PASS  {name}")


def bad(name, detail):
    FAILURES.append(f"{name}: {detail}")
    print(f"  FAIL  {name}: {detail}")


# ---------------------------------------------------------------- locate code
def find_scanner():
    """The shipped scanner file. Never silently skip: if it cannot be found
    the test FAILS, because a test that inspects nothing proves nothing."""
    cands = []
    env = os.environ.get("REACTION_SCANNER")
    if env:
        cands.append(env)
    cands += [
        os.path.join(REPO, "..", "minimax-cloud-outputs", "scripts",
                     "earnings_reaction_scanner.py"),
        "/workspace/scripts/earnings_reaction_scanner.py",
        os.path.join(REPO, "..", "..", "minimax-cloud-outputs", "scripts",
                     "earnings_reaction_scanner.py"),
        os.path.join("/workspace", "repo-outputs", "scripts",
                     "earnings_reaction_scanner.py"),
    ]
    for c in cands:
        if c and os.path.exists(c):
            return os.path.abspath(c)
    return None


def exec_pure(path):
    """Exec the scanner's pure region with TRIPWIRES on every side effect.

    Returns (namespace, calls). `calls` lists the side effects that happened.

    Why the tripwires are not optional: the self-heal's FUNCTION DEFINITIONS sit
    inside the region (only its CALL is outside it). If that call ever moved
    inside, a plain exec would run the real self-heal - which fetches the
    remote script and RE-EXECS, replacing the file under test and re-running
    this test forever. With the tripwires the region cannot reach the network,
    the filesystem or the process table at all, and the attempt is RECORDED so
    the test can fail with a message instead of hanging.
    """
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    if "# ==== PURE-HELPERS-BEGIN" not in src or "# ==== PURE-HELPERS-END" not in src:
        raise RuntimeError("the scanner has no PURE-HELPERS markers - the test cannot "
                           "load it without triggering the self-heal")
    body = src.split("# ==== PURE-HELPERS-BEGIN")[1]
    body = body.split("# ==== PURE-HELPERS-END")[0]
    body = "\n".join(body.split("\n")[1:])
    calls = []

    def trip(name):
        def _boom(*a, **k):
            calls.append(name)
            raise AssertionError(f"the pure region called {name}")
        return _boom

    class TripSubprocess:
        run = staticmethod(trip("subprocess.run"))
        PIPE = subprocess.PIPE

    class TripOS:
        execv = staticmethod(trip("os.execv"))
        remove = staticmethod(trip("os.remove"))
        makedirs = staticmethod(trip("os.makedirs"))
        path = os.path
        environ = os.environ      # the REAL environ: the fetch reads GITHUB_TOKEN
                                   # from it, and a missing attribute would abort
                                   # the flow BEFORE the tripwire is reached

    ns = {"json": json, "subprocess": TripSubprocess, "time": __import__("time"),
          "datetime": datetime, "os": TripOS, "sys": sys, "re": re, "__file__": path}
    exec(compile(body, path, "exec"), ns)
    return ns, calls


def load_pure(path):
    """The scanner's side-effect-free namespace. Fails loudly if the region
    performed a side effect - it must never run the self-heal."""
    ns, calls = exec_pure(path)
    if calls:
        raise RuntimeError(
            f"the pure-helpers region performed a side effect ({sorted(set(calls))}) - "
            f"the self-heal CALL must stay BELOW the PURE-HELPERS-END marker, or this "
            f"test would re-exec and replace the file under test")
    return ns


def test_pure_region_has_no_side_effects(path):
    """A0 — exec'ing the pure region must not touch the network, the
    filesystem or the process table."""
    try:
        _, calls = exec_pure(path)
    except AssertionError as exc:
        bad("A0-pure-region", str(exc))
        return
    if calls:
        bad("A0-pure-region", f"executing the pure region called {sorted(set(calls))} — "
                             f"the region must not touch the network, the filesystem or "
                             f"the process table")
        return
    ok("A0 the pure-helpers region executes with no network, no file write and "
       "no re-exec")


# ------------------------------------------------------------------ part A
def test_pipeline(ns):
    ET = ns["ET"]

    def ts(s):
        return datetime.datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=ET).timestamp()

    # A1 / A2 — the window in ET, winter and summer.
    for day, label, off, u0, u1 in (
            (datetime.date(2026, 1, 15), "winter (EST, UTC-5)", 5, 9, 14),
            (datetime.date(2026, 7, 15), "summer (EDT, UTC-4)", 4, 8, 13)):
        start, end = ns["premarket_window_utc"](day)
        s_et = start.astimezone(ET)
        e_et = end.astimezone(ET)
        if (s_et.hour, s_et.minute) != (4, 0):
            bad(f"A-window-{label}", f"the window opens at {s_et:%H:%M} ET, expected 04:00")
            continue
        if (e_et.hour, e_et.minute) != (9, 30):
            bad(f"A-window-{label}", f"the window closes at {e_et:%H:%M} ET, expected 09:30")
            continue
        # the UTC bounds must reflect the venue's offset on THAT date
        if (start.hour, start.minute) != (u0, 0) or (end.hour, end.minute) != (u1, 30):
            bad(f"A-window-{label}",
                f"the UTC bounds are {start:%H:%M}-{end:%H:%M}, expected "
                f"{u0:02d}:00-{u1:02d}:30 for UTC-{off}")
            continue
        ok(f"A1/A2 pre-market window is 04:00-09:30 ET on a {label} date")

    # A3 — the base close is the IMMEDIATELY prior session.
    # US: Yahoo's AAPL feed as it stood at 08:02 ET on 2026-11-03. The Nov 2
    # bar carries a different ET stamp than the earlier bars because the DST
    # change moved the market open by an hour — a modal time-of-day filter
    # kept the OLDER bars and rolled the base back to the prior-prior session.
    us_bars = [(ts("2026-10-22 09:30"), 348.22), (ts("2026-10-23 09:30"), 347.73),
               (ts("2026-10-26 09:30"), 343.91), (ts("2026-10-27 09:30"), 347.10),
               (ts("2026-10-28 09:30"), 343.83), (ts("2026-10-29 09:30"), 348.91),
               (ts("2026-10-30 09:30"), 344.63), (ts("2026-11-02 09:30"), 338.32)]
    now = datetime.datetime(2026, 11, 3, 8, 2, tzinfo=ET)
    s = ns["resolve_session_bars"](us_bars, False, now)
    if s["last_date"] != "2026-11-02" or s["last"] != 338.32:
        bad("A3-us-base", f"the base is {s['last_date']} / {s['last']} — expected the "
                          f"immediately prior session 2026-11-02 / 338.32")
    elif s["ref_date"] != "2026-10-30" or s["ref"] != 344.63:
        bad("A3-us-base", f"the reference close is {s['ref_date']} / {s['ref']} — "
                          f"expected 2026-10-30 / 344.63")
    elif s["prior_close"] != 338.32:
        bad("A3-us-base", f"the pre-market base is {s['prior_close']}, expected 338.32")
    else:
        ok("A3 US base close is the immediately prior session (Nov 2), not the "
           "prior-prior (Oct 30)")

    # AU: QAN.AX as it stood at 08:05 ET on 2026-11-04. The ASX stamps shift at
    # the DST boundary too (19:00 -> 18:00 ET), which is what cost the
    # 2026-11-04 run 24 of its 25 ASX rows.
    au_bars = [(ts("2026-10-22 19:00"), 8.42), (ts("2026-10-25 19:00"), 8.40),
               (ts("2026-10-26 19:00"), 8.65), (ts("2026-10-27 19:00"), 8.70),
               (ts("2026-10-28 19:00"), 8.68), (ts("2026-10-29 19:00"), 8.79),
               (ts("2026-11-01 18:00"), 8.80), (ts("2026-11-02 18:00"), 9.36),
               (ts("2026-11-03 18:00"), 8.90)]
    now2 = datetime.datetime(2026, 11, 4, 8, 5, tzinfo=ET)
    s2 = ns["resolve_session_bars"](au_bars, False, now2)
    if s2["last_date"] != "2026-11-03" or s2["last"] != 8.90:
        bad("A3-au-base", f"the base is {s2['last_date']} / {s2['last']} — expected the "
                          f"immediately prior session 2026-11-03 / 8.90")
    elif s2["ref_date"] != "2026-11-02" or s2["ref"] != 9.36:
        bad("A3-au-base", f"the reference close is {s2['ref_date']} / {s2['ref']} — "
                          f"expected 2026-11-02 / 9.36")
    else:
        ok("A3 ASX base close is the immediately prior session, not the pre-DST one")

    # A4 — a print at 09:15 ET is INSIDE the window.
    pm = [(ts("2026-11-03 03:50"), 1.0), (ts("2026-11-03 04:00"), 2.0),
          (ts("2026-11-03 09:15"), 3.0), (ts("2026-11-03 09:29"), 4.0),
          (ts("2026-11-03 09:30"), 5.0), (ts("2026-11-03 09:35"), 6.0)]
    got = [d.strftime("%H:%M") for d, _ in ns["select_premarket_bars"](pm, now)]
    if got != ["04:00", "09:15", "09:29"]:
        bad("A4-premarket-window", f"the window selected {got} — expected "
                                   f"['04:00', '09:15', '09:29']")
    else:
        ok("A4 the window keeps the 09:00-09:29 ET prints and drops 03:50 / 09:30")


# ------------------------------------- venue-correct rows and symbol fallback
#
# A TICKER IS NOT A COMPANY, AND A VENUE'S OWN TICKER IS NOT YAHOO'S SYMBOL.
#
# Measured 2026-12-01 (cron #15b): TradingView lists Schaeffler AG as "SHA0"
# on XETR and "SHA" on GETTEX; Yahoo carries "SHA0.DE" and NOT "SHA.DE". The
# GETTEX row sorted above the XETR one, took Germany's last per-market slot
# and then died at the reference-close gate, so Germany published 3 rows
# instead of 4 and Salzgitter AG was missing from the artifact.
#
# The deeper fact: the SECONDARY venue's quote is not the official close and
# it implies a DIFFERENT reference base. On the measured German pool every
# multi-venue company showed it - the XETR row's implied base equals Yahoo's
# prior close to the cent, the GETTEX row's does not:
#
#     GXI    XETR 33.98 +11.63% -> 30.44 (= Yahoo)   GETTEX 34.00 +6.45% -> 31.94
#     NDX1   XETR 36.78  +3.32% -> 35.60 (= Yahoo)   GETTEX 37.42 +4.53% -> 35.80
#     AIXA   XETR 28.62  +3.25% -> 27.72 (= Yahoo)   GETTEX 28.86 +4.34% -> 27.66
#     SHA0   XETR  5.39  +3.65% ->  5.20 (= Yahoo)   GETTEX  5.36 +4.08% ->  5.15
#     CBK    XETR 33.06  +2.93% -> 32.12 (= Yahoo)   GETTEX 33.13 +3.86% -> 31.90
#     BAYN   XETR 54.32  +3.31% -> 52.58 (= Yahoo)   GETTEX 54.14 +3.48% -> 52.32
#
# The fixtures below are those measured rows.
def _mkrow(ns, **kw):
    """One scanner row in the shape the pipeline's pools use."""
    d = [None] * len(ns["SCANNER_COLS"])
    for k, v in kw.items():
        d[ns["IDX"][k]] = v
    return {"market": "germany", "suffix": ".DE", "d": d}


def _venue_failures(ns):
    """Run the venue rules against a namespace. Returns a list of failures.

    Kept separate from ok()/bad() so the FAULT-INJECTION test can run the
    SAME assertions against a deliberately broken scanner.
    """
    fails = []

    def mk(**kw):
        return _mkrow(ns, **kw)

    # A5 - one company, two tickers, two venues: the PRIMARY venue wins.
    rows = [
        mk(name="SHA", description="Schaeffler AG", exchange="GETTEX", close=5.36,
           change=4.078, volume=24381, market_cap_basic=4913399966, currency="EUR"),
        mk(name="SHA0", description="Schaeffler AG", exchange="XETR", close=5.39,
           change=3.654, volume=990581, market_cap_basic=4913399966, currency="EUR"),
    ]
    kept, dropped = ns["prefer_primary_venue"](rows, "germany")
    if len(kept) != 1:
        fails.append(f"A5 kept {len(kept)} rows for one company, expected 1")
    elif ns["g"](kept[0]["d"], "exchange") != "XETR":
        fails.append(f"A5 kept the {ns['g'](kept[0]['d'], 'exchange')} row, expected XETR")
    elif ns["g"](kept[0]["d"], "name") != "SHA0":
        fails.append(f"A5 kept {ns['g'](kept[0]['d'], 'name')}, expected SHA0")
    if dropped != 1:
        fails.append(f"A5 dropped {dropped} rows, expected 1")

    # A6 - the SAME ticker on two venues: the primary venue's print wins, and
    # it is the one whose implied base matches Yahoo's prior close (the FWB
    # row implies 5.17 against Yahoo's 5.20 - 0.58%, outside the 0.5%
    # tolerance, so keeping it would drop the company).
    rows = [
        mk(name="SHA0", description="Schaeffler AG", exchange="FWB", close=5.42,
           change=4.836, volume=5766, market_cap_basic=4913399966, currency="EUR"),
        mk(name="SHA0", description="Schaeffler AG", exchange="XETR", close=5.39,
           change=3.654, volume=990581, market_cap_basic=4913399966, currency="EUR"),
    ]
    kept, dropped = ns["prefer_primary_venue"](rows, "germany")
    if len(kept) != 1 or ns["g"](kept[0]["d"], "exchange") != "XETR":
        got = [ns["g"](r["d"], "exchange") for r in kept]
        fails.append(f"A6 kept {got}, expected ['XETR']")
    if dropped != 1:
        fails.append(f"A6 dropped {dropped} rows, expected 1")

    # A7 - two DIFFERENT companies that share a description are NOT merged.
    rows = [
        mk(name="AAAA", description="JTEC Corporation", exchange="XETR", close=100.0,
           change=1.0, volume=1000, market_cap_basic=111111111, currency="JPY"),
        mk(name="BBBB", description="JTEC Corporation", exchange="TSE", close=200.0,
           change=1.0, volume=1000, market_cap_basic=999999999, currency="JPY"),
    ]
    kept, dropped = ns["prefer_primary_venue"](rows, "japan")
    if len(kept) != 2 or dropped != 0:
        fails.append(f"A7 merged two companies with different caps: kept {len(kept)}, "
                     f"dropped {dropped}")

    # A8 - a group with NO primary-venue row is left alone: a rule that
    # guesses is worse than a rule that leaves the row alone.
    rows = [
        mk(name="CCCC", description="Regional AG", exchange="GETTEX", close=10.0,
           change=1.0, volume=10, market_cap_basic=555555555, currency="EUR"),
        mk(name="CCCC", description="Regional AG", exchange="SWB", close=10.05,
           change=1.0, volume=10, market_cap_basic=555555555, currency="EUR"),
    ]
    kept, dropped = ns["prefer_primary_venue"](rows, "germany")
    if len(kept) != 2 or dropped != 0:
        fails.append(f"A8 dropped rows with no primary venue: kept {len(kept)}, "
                     f"dropped {dropped}")

    # A9 - a price outside the band is NOT the same instrument.
    rows = [
        mk(name="DDDD", description="Far AG", exchange="XETR", close=10.0,
           change=1.0, volume=10, market_cap_basic=555555555, currency="EUR"),
        mk(name="EEEE", description="Far AG", exchange="GETTEX", close=20.0,
           change=1.0, volume=10, market_cap_basic=555555555, currency="EUR"),
    ]
    kept, dropped = ns["prefer_primary_venue"](rows, "germany")
    if len(kept) != 2 or dropped != 0:
        fails.append(f"A9 merged rows whose closes are 100% apart: kept {len(kept)}, "
                     f"dropped {dropped}")
    return fails


def _identity_failures(ns):
    fails = []
    sc = ns["same_company"]
    if not sc(["Schaeffler AG"], "Schaeffler AG"):
        fails.append("same_company rejected the same issuer")
    if not sc(["Bayer Aktiengesellschaft", "BAYER AG"], "Bayer AG"):
        fails.append("same_company rejected Yahoo's long form of the same issuer")
    if sc(["Siemens Energy AG"], "Salzgitter AG"):
        fails.append("same_company accepted a DIFFERENT issuer")
    if ns["company_key"]("Siemens Energy AG") != ns["company_key"]("Siemens Energy"):
        fails.append("company_key does not fold the legal form away")
    return fails


def _fallback_failures(ns):
    """The symbol fallback: resolve a missing symbol through a sibling, refuse
    a different company, and never multiply the calls on a transient failure.
    """
    fails = []
    saved_pct = ns.get("yahoo_pct")
    saved_idx = ns.get("COMPANY_SYMBOLS")
    try:
        def make_pct(answers):
            calls = []

            def fake(sym, live_session=False, now_et=None):
                calls.append(sym)
                status, names, meta = answers.get(sym, (404, [], None))
                ns["YAHOO_LAST_STATUS"] = status
                ns["YAHOO_LAST_NAMES"][:] = names
                return meta
            fake.calls = calls
            return fake

        good = {"pct": 3.654, "ref_close": 5.20, "date": "2026-12-01",
                "ref_date": "2026-11-30", "prior_close": 5.20,
                "prior_close_date": "2026-11-30", "avg_daily_move": 3.0,
                "prev_move": 1.0, "mode": "closed", "last_close": 5.39}
        ns["COMPANY_SYMBOLS"] = {("germany", "SCHAEFFLER"): {"SHA": 5.36, "SHA0": 5.39}}

        # A10 - the primary symbol does not exist; the sibling spelling does.
        fake = make_pct({"SHA.DE": (404, [], None),
                         "SHA0.DE": (200, ["Schaeffler AG"], good)})
        ns["yahoo_pct"] = fake
        y, used, missing = ns["resolve_reference_close"](
            "SHA", 5.36, "SHA.DE", ".DE", "germany", "Schaeffler AG", False)
        if y is None:
            fails.append("A10 the sibling spelling did not resolve the reference close")
        elif used != "SHA0.DE":
            fails.append(f"A10 resolved through {used}, expected SHA0.DE")
        if fake.calls != ["SHA.DE", "SHA0.DE"]:
            fails.append(f"A10 called {fake.calls}, expected the primary then the sibling")

        # A11 - a fallback that resolves to ANOTHER company is refused.
        fake = make_pct({"SHA.DE": (404, [], None),
                         "SHA0.DE": (200, ["Siemens Energy AG"], good)})
        ns["yahoo_pct"] = fake
        y, used, missing = ns["resolve_reference_close"](
            "SHA", 5.36, "SHA.DE", ".DE", "germany", "Schaeffler AG", False)
        if y is not None:
            fails.append("A11 a fallback that names ANOTHER company was accepted")
        if "SHA0.DE" not in (missing or []):
            fails.append(f"A11 the refused fallback is not reported: {missing}")

        # A12 - a transient failure is NOT retried under another spelling:
        # that would multiply the very calls that are already failing.
        fake = make_pct({"SHA.DE": (429, [], None)})
        ns["yahoo_pct"] = fake
        y, used, missing = ns["resolve_reference_close"](
            "SHA", 5.36, "SHA.DE", ".DE", "germany", "Schaeffler AG", False)
        if y is not None:
            fails.append("A12 a transient failure resolved")
        if missing:
            fails.append(f"A12 a transient failure was reported as a missing symbol: {missing}")
        if fake.calls != ["SHA.DE"]:
            fails.append(f"A12 called {fake.calls} - a transient failure must not be retried")

        # A13 - a sibling that prices a DIFFERENT instrument (another share
        # class) is never offered as a fallback.
        ns["COMPANY_SYMBOLS"] = {("germany", "SCHAEFFLER"): {"SHA": 5.36, "SHA_P": 4.90}}
        fake = make_pct({"SHA.DE": (404, [], None),
                         "SHA_P.DE": (200, ["Schaeffler AG"], good)})
        ns["yahoo_pct"] = fake
        y, used, missing = ns["resolve_reference_close"](
            "SHA", 5.36, "SHA.DE", ".DE", "germany", "Schaeffler AG", False)
        if y is not None:
            fails.append("A13 a fallback that prices another share class was accepted")
        if fake.calls != ["SHA.DE"]:
            fails.append(f"A13 called {fake.calls} - a sibling at another price must not "
                         "be tried")

        # A14 - the RESOLVED symbol must price this row's instrument too.
        ns["COMPANY_SYMBOLS"] = {("germany", "SCHAEFFLER"): {"SHA": 5.36, "SHA0": 5.39}}
        far = dict(good)
        far["last_close"] = 5.80          # 8% away from the row's own close
        fake = make_pct({"SHA.DE": (404, [], None),
                         "SHA0.DE": (200, ["Schaeffler AG"], far)})
        ns["yahoo_pct"] = fake
        y, used, missing = ns["resolve_reference_close"](
            "SHA", 5.36, "SHA.DE", ".DE", "germany", "Schaeffler AG", False)
        if y is not None:
            fails.append("A14 a fallback whose price does not match the row was accepted")
    finally:
        ns["yahoo_pct"] = saved_pct
        ns["COMPANY_SYMBOLS"] = saved_idx
    return fails


def test_venue_and_symbol_fallback(ns):
    """A5-A12 - the venue rules, the symbol fallback and the identity check."""
    fails = _venue_failures(ns) + _identity_failures(ns) + _fallback_failures(ns)
    for f in fails:
        bad("A-venue/fallback", f)
    if not fails:
        ok("A5-A12 one company keeps one row (the primary venue's), a missing symbol "
           "resolves through a sibling spelling of the SAME company, and a transient "
           "failure is never retried")


def test_venue_rules_bite(scanner_path):
    """FAULT INJECTION - the venue rules must actually bite.

    A rule that is never exercised proves nothing: this mutates the shipped
    scanner so the primary-venue preference is a no-op, and the SAME
    assertions must then FAIL. If they still pass, the test is vacuous.
    """
    src = open(scanner_path, encoding="utf-8").read()
    mutated = src.replace('    primary = primary or PRIMARY_VENUE.get(market)',
                           '    primary = None  # FAULT INJECTION')
    if mutated == src:
        bad("A-fault-injection", "the mutation did not change the scanner - the test "
                                 "would be vacuous")
        return
    tmpdir = tempfile.mkdtemp()
    try:
        path = os.path.join(tmpdir, "mutated_scanner.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(mutated)
        try:
            ns = load_pure(path)
        except Exception as exc:
            bad("A-fault-injection", f"the mutated scanner could not be loaded: {exc}")
            return
        fails = _venue_failures(ns)
        if not fails:
            bad("A-fault-injection", "the venue rules still passed against a scanner "
                                     "with the primary-venue preference disabled - the "
                                     "test proves nothing")
        else:
            ok(f"A-fault-injection the venue rules bite ({len(fails)} assertion(s) failed "
               "against the mutated scanner)")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

# ------------------------------------------------------- synthetic artifact
CONFORMING_ARTIFACT = """# Earnings reaction scanner — 2026-11-05

- Cron: `0 8 * * 1-5` America/New_York (weekdays, 08:00 ET)
- Fire time (ET): 2026-11-05 08:03:11 Wed
- Run type: `scheduled_scan`
- artifact_contract: REACTION_ARTIFACT_V2
- ref_close_source: yahoo_chart_daily (Yahoo Finance daily chart bars)

## TL;DR

- 1 AMC reactions, 1 pre-market gaps, 0 without extended-hours data; 1 EU/UK and 1 ASX movers.

## Actionable read

- **Move vs this name's own history.** The `Move vs avg daily` column divides the
  reaction by the name's own mean absolute daily move.
- **US-listed and tradeable vs foreign-only.** 1 published reactions are on a
  US venue; 1 more foreign reactions have a US ADR line; 0 are foreign-only.
- **Not yet fully priced — US (hypothesis, not a recommendation).**
  HLMN — -4.65%, 1.55x that average. Hypothesis only.

## US — Headline table

| Ticker | Venue | Close | Chg % | Pre-mkt % | Post-mkt % | Move vs avg daily | Ref close | Ref source | Ref asof | US tradeable | Last earnings | Tag | Earn | Catalyst |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| HLMN | NASDAQ | 8.39 | 7.56 | -4.65 | — | 1.6x | 8.39 | yahoo_chart_daily | 2026-11-04 | US-listed | 2026-11-04 (1d ago) | PRE_GAP | N | Hillman Q3 adj EPS $0.22 vs $0.21 |

## US — QUIET one-liners

| Ticker | Venue | Chg % | Pre-mkt % | Post-mkt % | Move vs avg daily | Ref close | Ref source | Ref asof | US tradeable | Earn | Catalyst |
|---|---|---|---|---|---|---|---|---|---|---|---|
| MPC | NYSE | -3.22 | 2.00 | — | 0.9x | 178.00 | yahoo_chart_daily | 2026-11-04 | US-listed | — | no catalyst lookup (outside the per-run budget) |

## EU/UK — Headline table

| Ticker | Market | Venue | Close | Chg % | Currency | Move vs avg daily | Ref close | Ref source | Ref asof | Session asof | Settle | US tradeable | Last earnings | Earn | Catalyst |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TMV | germany | XETR | 12.40 | -27.18 | EUR | 6.2x | 42.90 | yahoo_chart_daily | 2026-11-04 | 2026-11-05 | live | ADR (OTC:TMVWY) | 2026-11-03 (2d ago) | Y | TeamViewer Q3 published; FY26 revenue guide cut to -1%/-2% cc |

## AU (ASX) — Headline table

| Ticker | Venue | Close | Chg % | Currency | Move vs avg daily | Ref close | Ref source | Ref asof | Session asof | Settle | US tradeable | Last earnings | Earn | Catalyst |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| QAN | ASX | 9.36 | 6.36 | AUD | 2.1x | 8.80 | yahoo_chart_daily | 2026-11-04 | 2026-11-05 | settled | ADR (OTC:QABSY) | 2026-10-29 (7d ago) | N | Not earnings. Brent -7.63% on US-Iran peace progress |

## APAC/Gulf — Headline table

| Ticker | Market | Venue | Close | Chg % | Currency | Move vs avg daily | Ref close | Ref source | Ref asof | Session asof | Settle | US tradeable | Last earnings | Earn | Catalyst |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| THG | thailand | SET | 2.10 | 8.40 | THB | 3.1x | 1.94 | yahoo_chart_daily | 2026-11-04 | 2026-11-05 | settled | none | 2026-11-03 (2d ago) | Y | Thai group Q3 results published Nov 4 |

## Source health

- scanner_calls: 39 | scanner_errors: 0
- pipeline_version: 2026-11-05.1
- yahoo_calls: 12 | yahoo_429: 0 | yahoo_errors: 0
- reference_close (screener vs Yahoo, resolved BEFORE the tables were built): agree=4 mismatch=0 unverified=0 stale_reference=0
- rows_dropped_stale_ref: 0 (rows whose screener-implied reference close disagreed with Yahoo's by more than 0.5%; they are dropped, not published)
- us_premarket_check: checked=1 within_1pp=1 within_3pp=1 unavailable=0
- degraded_sources: 2
  (the chat reply's `errors:` MUST equal this number - one entry per degraded
  source, not one per run)
  1. yahoo_chart_api.rate_limited — 3 fetches returned HTTP 429
  2. yahoo_chart_api.reference_close_unresolved — TMV: the reference close could not be resolved

## Audit line

`earnings-reaction target=earnings-reactions:2026-11-05 candidates=12 amc_reactions=1 pre_gaps=1 eu_reactions=1 asx_reactions=1 catalyst_lookups=4 bod=0 rows_dropped_stale_ref=0 degraded_sources=2`
"""

CONFORMING_REPLY = """### Signal
- HLMN -4.65% pre-market, 1.6x its own average daily move.

### Method & caveats

- The reference close comes from Yahoo's daily chart bars.

### Files

- earnings/2026-11-05-reactions.md

### Push / errors

- push: ok
- errors: 2
"""

# ------------------------------------------------- the settlement artifact
# The 12:15 ET settlement pass publishes a DIFFERENT artifact: the EU/UK
# session has closed, so the same rows carry their SETTLED close and move,
# beside the 08:00 ET scan move. It has NO US section - at 12:15 ET the US
# session is OPEN, so a live intraday price must never be published as a
# close.
CONFORMING_SETTLE_ARTIFACT = """# Earnings reaction scanner — 2026-11-11 (EU settlement pass)

- Cron: `15 12 * * 1-5` America/New_York (weekdays, 12:15 ET)
- Fire time (ET): 2026-11-11 12:16:04 Tue
- Run type: `settlement_pass` — the EU/UK session has closed, so the same rows
  as the 08:00 ET scan are republished with their SETTLED close and move.
- artifact_contract: REACTION_ARTIFACT_V2
- morning_artifact: earnings/2026-11-11-reactions.md
- Status: `ok`

## TL;DR

- 2 EU/UK rows republished with their SETTLED close and move.

## EU/UK — Settled table

| Ticker | Market | Venue | Close | Chg % | Move @08:00 | Δ vs scan | Currency | Move vs avg daily | Ref close | Ref source | Ref asof | Session asof | Settle | US tradeable | Last earnings | Earn | Catalyst |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TMV | germany | XETR | 11.90 | -25.60 | -27.18 | +1.58 | EUR | 5.7x | 42.90 | yahoo_chart_daily | 2026-11-10 | 2026-11-11 | settled | ADR (OTC:TMVWY) | 2026-11-03 (2d ago) | Y | TeamViewer Q3 published; FY26 revenue guide cut |
| KNO | uk | LSE | 1084.49 | -11.83 | -12.40 | +0.57 | GBX | 9.2x | 1230.00 | yahoo_chart_daily | 2026-11-10 | 2026-11-11 | settled | none | 2026-11-11 (0d ago) | Y | H1 FY26 interim results Nov 11: revenue +37%, gross margin down to 43.1% |

## Source health

- scanner_calls: 34 | scanner_errors: 0
- pipeline_version: 2026-11-11.1
- rows_dropped_stale_ref: 0 (rows whose screener-implied reference close disagreed with Yahoo's by more than 0.5%; they are dropped, not published)
- degraded_sources: 0
  (none - every source answered for every published row)

## Audit line

`earnings-reaction mode=settle target=earnings-reactions:2026-11-11 eu_rows=2 scan_matched=2 scan_to_settle_median_pp=1.08 catalyst_lookups=2 rows_dropped_stale_ref=0 degraded_sources=0`
"""


# ------------------------------------------- B2. the MONDAY AU reference close
# THE 2026-11-09 REGRESSION. On a Monday scan the checker's AU floor was one
# day NEWER than the label the pipeline can emit, so a perfectly correct
# artifact was rejected: 25 of 25 ASX rows failed. An ASX daily bar is
# stamped at the session OPEN - 18:00 ET the previous day after the ASX DST
# change - so the Friday Nov 6 ASX close of 5.73 carries the label
# 2026-11-05. The floor walked the SESSION calendar but forgot the one-day
# stamp shift; on Tue-Fri scans the two cancelled out, which is why the bug
# stayed hidden through 2026-11-04..11-06.
#
# This fixture is a MONDAY (2026-11-09) scan: the US base is Thursday Nov 5,
# the EU base is Friday Nov 6, and the AU base is the Friday Nov 6 session
# LABELLED 2026-11-05 by its ET stamp.
def _monday_artifact():
    t = CONFORMING_ARTIFACT
    t = t.replace("# Earnings reaction scanner — 2026-11-05",
                  "# Earnings reaction scanner — 2026-11-09")
    t = t.replace("- Fire time (ET): 2026-11-05 08:03:11 Wed",
                  "- Fire time (ET): 2026-11-09 08:03:11 Mon")
    # US rows: the reported session is Friday Nov 6, so the base is Thu Nov 5.
    t = t.replace("| yahoo_chart_daily | 2026-11-04 | US-listed |",
                  "| yahoo_chart_daily | 2026-11-05 | US-listed |")
    # EU row: the EU session is LIVE on the scan date (it opens 03:00 ET, so
    # its base carries the Friday Nov 6 SESSION date), so its base is Nov 6.
    t = t.replace("| yahoo_chart_daily | 2026-11-04 | 2026-11-05 | live | ADR (OTC:TMVWY) |",
                  "| yahoo_chart_daily | 2026-11-06 | 2026-11-09 | live | ADR (OTC:TMVWY) |")
    # AU row: the Friday Nov 6 ASX session, labelled 2026-11-05 by its ET stamp.
    t = t.replace("| yahoo_chart_daily | 2026-11-04 | 2026-11-05 | settled | ADR (OTC:QABSY) |",
                  "| yahoo_chart_daily | 2026-11-05 | 2026-11-06 | settled | ADR (OTC:QABSY) |")
    # APAC row: the Nov 6 session, labelled 2026-11-05 by its ET stamp (most
    # APAC venues open the evening before, ET).
    t = t.replace("| yahoo_chart_daily | 2026-11-04 | 2026-11-05 | settled | none | 2026-11-03 (2d ago) | Y |",
                  "| yahoo_chart_daily | 2026-11-05 | 2026-11-06 | settled | none | 2026-11-03 (2d ago) | Y |")
    t = t.replace("earnings-reactions:2026-11-05", "earnings-reactions:2026-11-09")
    return t


MONDAY_ARTIFACT = _monday_artifact()
MONDAY_REPLY = CONFORMING_REPLY.replace("earnings/2026-11-05-reactions.md",
                                         "earnings/2026-11-09-reactions.md")


# ---------------------------------------------- D. the Pass B2 (pre-market gap)
# The US pre-market gap scan landed in pipeline 2026-11-15.2. From that version
# the artifact MUST publish the pass's coverage in source health and name six
# passes in its `Method:` line - a pass that is not published is a pass that
# did not happen.
#
# The fixture is built from the conforming artifact so the ONLY differences are
# the ones the new gate is about: the `Method:` line, the pipeline version, and
# the Pass B2 coverage line (plus the calendar-contract lines that the 2026-11-15.1
# gate already required at this version).
CONFORMING_B2_ARTIFACT = (CONFORMING_ARTIFACT
    .replace("- Run type: `scheduled_scan`",
             "- Run type: `scheduled_scan`\n"
             "- Method: 6 passes (US top-200 mcap, US prior-session movers, US pre-market gaps,\n"
             "  EU/UK movers, ASX movers, APAC/Gulf movers). Volume floor 10,000 on every session-volume\n"
             "  pass; Pass B2 floors PRE-market volume at 10,000 shares; `country` filter for\n"
             "  primary listings; exchange drop-list applied.")
    .replace("- pipeline_version: 2026-11-05.1",
             "- pipeline_version: 2026-11-15.2\n"
             "- earnings_field_stale_rows: 0\n"
             "- earnings_tiers: fresh=1 near=0\n"
             "- catalyst_budget: 5 US + 3 EU + 2 AU + 3 APAC/Gulf = 13 lookups per run\n"
             "- pass_b2 (US pre-market gap scan - \"gapped today, flat yesterday\"): "
             "candidates=28 deduped_against_pass_a_b=3 published=25 (up=22 down=6)"))

# The exact text of the Pass B2 coverage line, so a fault-injection mutation
# can remove it and be proved to be a NO-OP check.
B2_COVERAGE_LINE = (
    "- pass_b2 (US pre-market gap scan - \"gapped today, flat yesterday\"): "
    "candidates=28 deduped_against_pass_a_b=3 published=25 (up=22 down=6)")


def test_pass_b2_gate():
    """The Pass B2 coverage must be published - and the gate must bite.

    The PASS path first: a conforming artifact that publishes the pass's
    coverage must be ACCEPTED, and the checker must SAY SO. A gate that only
    speaks on its failure path cannot be told apart from a gate that was never
    reached.
    """
    rc, out = run_checker(CONFORMING_B2_ARTIFACT, CONFORMING_REPLY)
    if rc != 0:
        bad("D-passb2-pass",
            f"the checker rejected an artifact that publishes the Pass B2 coverage "
            f"(exit {rc}):\n{out}")
    else:
        ok("D the checker accepts an artifact that publishes the Pass B2 coverage")
    if "Pass B2 coverage" not in out:
        bad("D-passb2-report",
            "the checker's success message does not report the Pass B2 coverage it "
            "checked - a gate that only speaks on its failure path is not a gate")
    else:
        ok("D the checker reports the Pass B2 coverage on its PASS path")

    # The FAILURE path: every mutation must make the checker FAIL, and each
    # mutation must actually change the text.
    cases = [
        ("C-passb2-coverage-missing",
         lambda t: t.replace("\n" + B2_COVERAGE_LINE, ""),
         "the Pass B2 coverage line was removed from source health"),
        ("C-passb2-method-five-passes",
         lambda t: t.replace("- Method: 6 passes (US top-200 mcap, US prior-session "
                             "movers, US pre-market gaps,",
                             "- Method: 5 passes (US top-200 mcap, US prior-session "
                             "movers,"),
         "the `Method:` line still named five passes"),
        ("C-passb2-method-without-gap-pass",
         lambda t: t.replace("US prior-session movers, US pre-market gaps,",
                             "US prior-session movers, US quiet names,"),
         "the `Method:` line named six passes but not the pre-market gap scan"),
        ("C-passb2-inconsistent-counts",
         lambda t: t.replace("candidates=28 deduped_against_pass_a_b=3 published=25",
                             "candidates=28 deduped_against_pass_a_b=3 published=30"),
         "the pass published more rows than it had new candidates"),
        ("C-passb2-dedup-over-candidates",
         lambda t: t.replace("candidates=28 deduped_against_pass_a_b=3 published=25",
                             "candidates=2 deduped_against_pass_a_b=30 published=0"),
         "the pass reported more dedupes than candidates"),
    ]
    tmpdir = tempfile.mkdtemp()
    try:
        for name, mutate, desc in cases:
            text = mutate(CONFORMING_B2_ARTIFACT)
            if text == CONFORMING_B2_ARTIFACT:
                bad(name, f"the mutation is a NO-OP ({desc}) - it would report a false "
                          f"'NOT CAUGHT'")
                continue
            rc, out = run_checker(text, CONFORMING_REPLY, tmpdir=tmpdir)
            if rc == 0:
                bad(name, f"the checker ACCEPTED a broken artifact ({desc})")
            else:
                ok(f"{name} the checker rejects: {desc}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    # The OLD artifact must still pass: the gate is version-gated, so it is a
    # regression gate for the NEW pipeline and not a retroactive verdict on an
    # artifact published before the pass existed.
    rc, out = run_checker(CONFORMING_ARTIFACT, CONFORMING_REPLY)
    if rc != 0:
        bad("D-passb2-old-artifact",
            f"the checker rejected an artifact published BEFORE the Pass B2 existed "
            f"(exit {rc}):\n{out}")
    else:
        ok("D the checker still accepts a pre-Pass-B2 artifact (the gate is "
           "version-gated)")


def test_monday_au_floor():
    """The AU floor must be the label the pipeline can actually emit."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("reaction_checker", CHECKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # (scan day, expected AU floor) — the floor is the base session minus the
    # one-day ET stamp shift.
    for scan_d, want in (("2026-11-09", "2026-11-05"),   # Monday
                          ("2026-11-10", "2026-11-08"),   # Tuesday
                          ("2026-11-06", "2026-11-04"),   # Friday
                          ("2026-11-05", "2026-11-03")):  # Thursday
        got = mod.min_ref_date(scan_d, "AU")
        if got != want:
            bad("B2-au-floor",
                f"min_ref_date({scan_d}, 'AU') is {got} — expected {want} (the AU "
                f"floor must be the base session minus the one-day ET stamp shift)")
            return
    ok("B2 the AU reference-close floor matches the label the pipeline emits "
       "(Monday included)")

    # And the Monday artifact must be ACCEPTED with that floor.
    rc, out = run_checker(MONDAY_ARTIFACT, MONDAY_REPLY)
    if rc != 0:
        bad("B2-monday-artifact",
            f"the checker rejected a correct MONDAY artifact (exit {rc}):\n{out}")
    else:
        ok("B2 the checker accepts a Monday-scan artifact with the ET-stamped "
           "AU base")

    # And the gate must still BITE: rolling the AU base back one session
    # (the 2026-11-04 stale-reference class) must be rejected.
    # The AU/APAC floor tolerates ONE session of label ambiguity (the same
    # session date can carry a label of D or D-1 depending on whether the bar
    # was stamped at its open or at its close), so the fault that the gate
    # MUST catch is a base rolled back TWO sessions.
    stale = MONDAY_ARTIFACT.replace(
        "| yahoo_chart_daily | 2026-11-05 | 2026-11-06 | settled | ADR (OTC:QABSY) |",
        "| yahoo_chart_daily | 2026-11-02 | 2026-11-06 | settled | ADR (OTC:QABSY) |")
    if stale == MONDAY_ARTIFACT:
        bad("B2-au-fault", "the AU fault mutation is a NO-OP — it would report a "
                           "false 'NOT CAUGHT'")
        return
    rc, out = run_checker(stale, MONDAY_REPLY)
    if rc == 0:
        bad("B2-au-fault", "the checker ACCEPTED a Monday artifact whose AU base "
                           "was rolled back one session")
    else:
        ok("B2 the checker rejects a Monday artifact whose AU base was rolled "
           "back two sessions")

    # The EU floor is EXACT (the EU venues open after midnight ET, so the bar's
    # ET date IS the session date), so a one-session rollback must be caught.
    stale_eu = MONDAY_ARTIFACT.replace(
        "| yahoo_chart_daily | 2026-11-06 | 2026-11-09 | live | ADR (OTC:TMVWY) |",
        "| yahoo_chart_daily | 2026-11-05 | 2026-11-09 | live | ADR (OTC:TMVWY) |")
    if stale_eu == MONDAY_ARTIFACT:
        bad("B2-eu-fault", "the EU fault mutation is a NO-OP - it would report a "
                           "false 'NOT CAUGHT'")
        return
    rc, out = run_checker(stale_eu)
    if rc == 0:
        bad("B2-eu-fault", "the checker ACCEPTED a Monday artifact whose EU base "
                           "was rolled back one session")
    else:
        ok("B2 the checker rejects a Monday artifact whose EU base was rolled "
           "back one session")


def test_checker_accepts_settlement():
    """The 12:15 ET settlement artifact has its own skeleton and must pass."""
    rc, out = run_checker(CONFORMING_SETTLE_ARTIFACT)
    if rc != 0:
        bad("B3-settlement", f"the checker rejected a conforming settlement artifact "
                             f"(exit {rc}):\n{out}")
    else:
        ok("B3 the checker accepts the settlement artifact")


def _dec02_settle_artifact():
    """The settlement artifact as it looks on a 2026-12-02 board.

    The 2026-12-02 contract (the fleet gate audit) gates the `prior sess %`
    column naming and the US-returnable statement on the board's OWN date, so
    a settlement board dated 2026-12-02 is the FIRST settlement artifact the
    new contract ever sees. Its EU/UK move column is the move of the session
    that just closed - today's settled move - so it keeps `Chg %`; the US
    session is open at 12:15 ET, so there is no US-returnable set to state.
    """
    t = CONFORMING_SETTLE_ARTIFACT
    t = t.replace("# Earnings reaction scanner — 2026-11-11 (EU settlement pass)",
                  "# Earnings reaction scanner — 2026-12-02 (EU settlement pass)")
    t = t.replace("- Fire time (ET): 2026-11-11 12:16:04 Tue",
                  "- Fire time (ET): 2026-12-02 12:15:00 Wed")
    t = t.replace("earnings/2026-11-11-reactions.md", "earnings/2026-12-02-reactions.md")
    # the session that settled on 2026-12-02, against its 2026-12-01 close
    t = t.replace("| yahoo_chart_daily | 2026-11-10 | 2026-11-11 | settled |",
                  "| yahoo_chart_daily | 2026-12-01 | 2026-12-02 | settled |")
    t = t.replace("| 2026-11-03 (2d ago) |", "| 2026-11-30 (2d ago) |")
    t = t.replace("| 2026-11-11 (0d ago) |", "| 2026-12-02 (0d ago) |")
    t = t.replace("H1 FY26 interim results Nov 11:", "H1 FY26 interim results Nov 30:")
    t = t.replace("earnings-reactions:2026-11-11", "earnings-reactions:2026-12-02")
    return t


DEC02_SETTLE_ARTIFACT = _dec02_settle_artifact()


def test_checker_accepts_dec02_settlement():
    """A settlement board dated 2026-12-02 must pass the 2026-12-02 contract.

    THE REGRESSION (2026-12-02). The new contract gates the `prior sess %`
    column naming on the board's own date, so the first settlement artifact
    published under it was rejected by the checker for a rule that belongs to
    the SCHEDULED leg: the settlement's `Chg %` is TODAY's settled move, not
    the reference session's move. The sibling rule (the US-returnable
    statement) was exempted for the settlement leg hours earlier; this rule
    was not, and it blocked the 12:15 ET slot's only artifact.
    """
    rc, out = run_checker(DEC02_SETTLE_ARTIFACT)
    if rc != 0:
        bad("B3-dec02-settlement",
            f"the checker rejected a conforming 2026-12-02 settlement artifact "
            f"(exit {rc}):\n{out}")
    else:
        ok("B3 the checker accepts a 2026-12-02 settlement artifact")


def test_dec02_settlement_gates_still_bite():
    """The exemption must not switch the settlement rules off for a new board."""
    cases = [
        ("C-dec02-settle-column-missing",
         lambda t: t.replace("| 2026-12-01 | 2026-12-02 | settled | ADR (OTC:TMVWY) |",
                             "| 2026-12-01 | 2026-12-02 | ADR (OTC:TMVWY) |"),
         "a 2026-12-02 settlement board lost its `settle` column"),
        ("C-dec02-settle-stale-session",
         lambda t: t.replace("| yahoo_chart_daily | 2026-12-01 | 2026-12-02 | settled | none |",
                             "| yahoo_chart_daily | 2026-11-30 | 2026-12-01 | settled | none |"),
         "a 2026-12-02 settlement row reports a session one day stale"),
    ]
    tmpdir = tempfile.mkdtemp()
    try:
        for name, mutate, desc in cases:
            text = mutate(DEC02_SETTLE_ARTIFACT)
            if text == DEC02_SETTLE_ARTIFACT:
                bad(name, f"the mutation is a NO-OP ({desc}) - it would report a false "
                          f"'NOT CAUGHT'")
                continue
            rc, out = run_checker(text, tmpdir=tmpdir)
            if rc == 0:
                bad(name, f"the checker ACCEPTED a broken artifact ({desc})")
            else:
                ok(f"{name} the checker rejects: {desc}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_settlement_and_verdict_gates():
    """The new gates must bite, and the settlement shape must be enforced."""
    cases = [
        ("C-settle-column-missing",
         lambda t: t.replace("| 2026-11-10 | 2026-11-11 | settled | ADR (OTC:TMVWY) |",
                             "| 2026-11-10 | 2026-11-11 | ADR (OTC:TMVWY) |"),
         "the settlement table lost its `settle` column"),
        ("C-settle-value-invalid",
         lambda t: t.replace("| 2026-11-10 | 2026-11-11 | settled | ADR (OTC:TMVWY) |",
                             "| 2026-11-10 | 2026-11-11 | maybe | ADR (OTC:TMVWY) |"),
         "a row's settlement state is neither live nor settled"),
        ("C-verdict-without-research",
         lambda t: t.replace("| Y | TeamViewer Q3 published; FY26 revenue guide cut |",
                             "| N | catalyst lookup not performed (the run's budget went elsewhere) |"),
         "a row published a verdict beside a catalyst cell that says the lookup was "
         "not performed"),
        ("C-market-cap",
         lambda t: t.replace(
             "| KNO | uk | LSE | 1084.49 | -11.83 |",
             "| KNO2 | uk | LSE | 1084.49 | -11.83 |"
             "| KNO3 | uk | LSE | 1084.49 | -11.83 |"
             "| KNO4 | uk | LSE | 1084.49 | -11.83 |"
             "| KNO5 | uk | LSE | 1084.49 | -11.83 |"),
         "one market took more rows than the per-market cap allows"),
        ("C-settlement-with-us-section",
         lambda t: t.replace("## EU/UK — Settled table",
                             "## US — Headline table\n\n"
                             "| Ticker | Venue | Close | Chg % | Pre-mkt % | Post-mkt % | Move vs avg daily | Ref close | Ref source | Ref asof | US tradeable | Last earnings | Tag | Earn | Catalyst |\n"
                             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                             "| X | NASDAQ | 1.00 | 1.00 | — | — | 1.0x | 1.00 | yahoo_chart_daily | 2026-11-04 | US-listed | 2026-11-03 (1d ago) | PRE_GAP | N | no fresh catalyst found |\n\n"
                             "## EU/UK — Settled table"),
         "the settlement artifact published a US section (the US session is open at 12:15 ET)"),
    ]
    tmpdir = tempfile.mkdtemp()
    try:
        for name, mutate, desc in cases:
            text = mutate(CONFORMING_SETTLE_ARTIFACT)
            if text == CONFORMING_SETTLE_ARTIFACT:
                bad(name, f"the mutation is a NO-OP ({desc}) - it would report a false "
                          f"'NOT CAUGHT'")
                continue
            rc, out = run_checker(text, tmpdir=tmpdir)
            if rc == 0:
                bad(name, f"the checker ACCEPTED a broken artifact ({desc})")
            else:
                ok(f"{name} the checker rejects: {desc}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def run_checker(artifact_text, reply_text=None, tmpdir=None):
    """Run the checker on a synthetic artifact. Returns (exit_code, stdout)."""
    tmpdir = tmpdir or tempfile.mkdtemp()
    a = os.path.join(tmpdir, "artifact.md")
    with open(a, "w", encoding="utf-8") as fh:
        fh.write(artifact_text)
    cmd = [sys.executable, CHECKER, a]
    if reply_text is not None:
        r = os.path.join(tmpdir, "reply.md")
        with open(r, "w", encoding="utf-8") as fh:
            fh.write(reply_text)
        cmd += ["--reply", r]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr)


def test_checker_accepts_conforming():
    rc, out = run_checker(CONFORMING_ARTIFACT, CONFORMING_REPLY)
    if rc != 0:
        bad("B-conforming", f"the checker rejected a conforming artifact (exit {rc}):\n{out}")
    else:
        ok("B the checker accepts a conforming artifact")


def test_checker_bites():
    """Every mutation must make the checker FAIL — and must actually change the text."""
    muts = [
        # 2026-12-02: a board on or after that date must name the move column
        # `prior sess %` and say which rows are US-returnable. The conforming fixture
        # is dated 2026-11-05, so these two cases move it forward and then strip the
        # two statements back out.
        ("C-no-prior-sess-column",
         lambda t: t.replace("2026-11-05", "2026-12-02").replace("Prior sess %", "Change %"),
         None, "the move column was renamed back to Change % on a 2026-12-02 board"),
        ("C-no-us-returnable",
         lambda t: t.replace("2026-11-05", "2026-12-02")
         .replace("US-listed and tradeable vs foreign-only", "rows vs rows")
         .replace("US-returnable", "rows").replace("US-actionable", "rows"),
         None, "a 2026-12-02 board does not say which rows are US-returnable"),
        ("C-no-marker",
         lambda t: t.replace("- artifact_contract: REACTION_ARTIFACT_V2",
                             "- artifact_contract: REACTION_ARTIFACT_V1"),
         None, "the capability marker was removed"),
        ("C-catalysts-section",
         lambda t: t.replace("## Source health",
                             "## Catalysts\n\n| Ticker | Region | Catalyst | Earnings-driven |\n"
                             "|---|---|---|---|\n| HLMN | US | dup | N |\n\n## Source health"),
         None, "a separate `## Catalysts` section was added"),
        ("C-duplicate-name",
         lambda t: t.replace("| MPC | NYSE | -3.22 |",
                             "| HLMN | NYSE | -3.22 |"),
         None, "a name appears twice"),
        ("C-missing-ref-source",
         lambda t: t.replace("| yahoo_chart_daily | 2026-11-04 | US-listed |",
                             "|  | 2026-11-04 | US-listed |"),
         None, "ref_close_source was blanked"),
        ("C-missing-ref-asof",
         lambda t: t.replace("| yahoo_chart_daily | 2026-11-04 | US-listed |",
                             "| yahoo_chart_daily |  | US-listed |"),
         None, "ref_close_asof was blanked"),
        ("C-missing-us-tradeable",
         lambda t: t.replace("| yahoo_chart_daily | 2026-11-04 | US-listed |",
                             "| yahoo_chart_daily | 2026-11-04 |  |"),
         None, "us_tradeable was blanked"),
        ("C-stale-ref-asof",
         lambda t: t.replace("| yahoo_chart_daily | 2026-11-04 | US-listed |",
                             "| yahoo_chart_daily | 2026-10-28 | US-listed |"),
         None, "a reference close older than the previous session was published"),
        ("C-errors-mismatch",
         None,
         lambda r: r.replace("- errors: 2", "- errors: 1"),
         "the reply's errors count did not match degraded_sources"),
        ("C-degraded-count-mismatch",
         lambda t: t.replace("- degraded_sources: 2", "- degraded_sources: 5"),
         None, "degraded_sources did not match the listed sources"),
        ("C-missing-rows-dropped",
         lambda t: t.replace("rows_dropped_stale_ref: 0 (rows whose",
                             "rows_dropped_stale_ref: (rows whose"),
         None, "rows_dropped_stale_ref was not published"),
        ("C-missing-section",
         lambda t: t.replace("## Actionable read\n", "## Notes\n"),
         None, "the Actionable read section was removed"),
        ("C-section-order",
         lambda t: t.replace("## Source health\n", "## Source health moved\n\n"
                             "## Actionable read moved\n"),
         None, "the sections were reordered"),
    ]
    tmpdir = tempfile.mkdtemp()
    try:
        for name, mutate, reply_mutate, desc in muts:
            artifact = CONFORMING_ARTIFACT
            reply = CONFORMING_REPLY
            if mutate is not None:
                artifact = mutate(CONFORMING_ARTIFACT)
            if reply_mutate is not None:
                reply = reply_mutate(CONFORMING_REPLY)
            if artifact == CONFORMING_ARTIFACT and reply == CONFORMING_REPLY:
                bad(name, f"the mutation is a NO-OP ({desc}) - it would report a false "
                          f"'NOT CAUGHT'")
                continue
            rc, out = run_checker(artifact, reply, tmpdir=tmpdir)
            if rc == 0:
                bad(name, f"the checker ACCEPTED a broken artifact ({desc})")
            else:
                ok(f"{name} the checker rejects: {desc}")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    print("A. pipeline behaviour")
    scanner = find_scanner()
    if not scanner:
        print("  FAIL  the scanner file could not be found — set REACTION_SCANNER or "
              "clone karizaco/minimax-cloud-outputs next to this repo")
        FAILURES.append("the scanner file could not be found")
    else:
        print(f"  (scanner: {scanner})")
        try:
            ns = load_pure(scanner)
        except Exception as exc:
            print(f"  FAIL  the scanner's pure region could not be loaded: {exc}")
            FAILURES.append(f"the scanner's pure region could not be loaded: {exc}")
        else:
            test_pure_region_has_no_side_effects(scanner)
            test_pipeline(ns)
            test_venue_and_symbol_fallback(ns)
            test_venue_rules_bite(scanner)

    print("B. the checker accepts a conforming artifact")
    test_checker_accepts_conforming()

    print("B2. the AU reference-close floor (the 2026-11-09 Monday regression)")
    test_monday_au_floor()

    print("B3. the settlement artifact and the new gates")
    test_checker_accepts_settlement()
    test_checker_accepts_dec02_settlement()
    test_dec02_settlement_gates_still_bite()
    test_settlement_and_verdict_gates()

    print("D. the Pass B2 (US pre-market gap scan) coverage gate")
    test_pass_b2_gate()

    print("C. fault injection — the checker must bite")
    test_checker_bites()

    print()
    print(f"{len(PASSED)} passed, {len(FAILURES)} failed")
    if FAILURES:
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
