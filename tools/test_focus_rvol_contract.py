#!/usr/bin/env python3
"""
test_focus_rvol_contract.py — hermetic test for check_focus_rvol_artifact.py.

A checker that has never been observed FAILING is a claim, not a check. This builds the two
shapes in a temp dir — a COMPLIANT artifact and the BROKEN shape that shipped on 2026-11-05
through 2026-11-11 — and asserts the checker exits 0 on the first and non-zero on the second.

No network. No repo checkout. Run:  python3 tools/test_focus_rvol_contract.py
"""

from __future__ import annotations

import csv
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKER = os.path.join(HERE, "check_focus_rvol_artifact.py")

CSV_HEADER = [
    "symbol", "universe", "close", "rvol_intraday_live", "rvol_now", "rvol_prev",
    "rvol_at_09_38", "rvol_trend", "prev_session_rvol", "prev_session_rvol_source",
    "prev_session_rvol_published", "denominator_drift_pct", "bucket", "tier",
    "pm_vol", "pm_vol_source", "data timestamp",
    # the audit columns the C18/C20 clauses need (see check_focus_rvol_artifact.py)
    "rvol_trend_delta", "rvol_vs_prev_session", "session_vol", "tv_avg10d",
    "pm_share_pct", "pm_vintage_drift_pct",
]

# symbol, rvol_now, prev_session_rvol, source, tier
COMPLIANT = [
    ("FROG", "focus", 1.8297, 0.9218, "recomputed_same_feed", "ALERT"),
    ("LASR", "focus", 1.8069, 1.4976, "recomputed_same_feed", "ALERT"),
    ("ETON", "focus", 2.7432, 2.3140, "recomputed_same_feed", "WATCH"),
    ("OKLO", "focus", 1.1530, 1.0666, "recomputed_same_feed", "-"),
    ("RHLD", "focus", 0.8226, "n/a", "unavailable", "-"),
    ("FRVO", "wider", 2.6090, 0.4100, "recomputed_same_feed", "ALERT"),
    ("PRAX", "wider", 1.4000, 0.5300, "recomputed_same_feed", "NEAR MISS"),
]

# The shape that actually shipped: no provenance column, every prior reading n/a, and
# seven names above the bar with no baseline at all.
BROKEN = [
    ("ETON", "focus", 2.7432, "n/a", "", "WATCH"),
    ("QNT", "focus", 2.0793, "n/a", "", "WATCH"),
    ("RGTI", "focus", 2.0711, "n/a", "", "WATCH"),
    ("TMDX", "focus", 2.0079, "n/a", "", "WATCH"),
    ("FLY", "focus", 1.9335, "n/a", "", "WATCH"),
    ("FROG", "focus", 1.8297, "n/a", "", "WATCH"),
    ("LASR", "focus", 1.8069, "n/a", "", "WATCH"),
    ("OKLO", "focus", 1.1530, "n/a", "", "-"),
    ("CYRX", "focus", 1.0834, "n/a", "", "-"),
    ("IONQ", "focus", 0.9534, "n/a", "", "-"),
    ("RHLD", "focus", 0.8226, "n/a", "", "-"),
    ("KRMN", "focus", 0.5168, "n/a", "", "-"),
]


# The shape the ENGINE shipped on 2026-11-12, before C18-C20 existed: the raw ratio is a
# RATIO divided by a SHARE COUNT (3.92e-07 instead of 0.05), the cross-check column is a
# literal "n/a", and the trend is measured against the previous session, so it contradicts
# the published rvol_now - rvol_prev.
MISCALED = [
    # rvol_prev numeric but the trend contradicts rvol_now - rvol_prev  -> C20
    ("FROG", "focus", 1.8297, 0.9218, "recomputed_same_feed", "ALERT", "3.92e-07", "2.9000",
     "ACCELERATING"),
    # rvol_prev never computed at all                                  -> C19
    ("LASR", "focus", 1.8069, 1.4976, "recomputed_same_feed", "ALERT", "1.13e-07", "n/a",
     "ACCELERATING"),
    # the raw ratio is a RATIO divided by a SHARE COUNT                  -> C18
    ("PRAX", "wider", 1.4000, 0.5300, "recomputed_same_feed", "NEAR MISS", "8.80e-08", "3.1000",
     "DECELERATING"),
]


def write_csv(path: str, rows, with_source: bool) -> None:
    header = list(CSV_HEADER) if with_source else [
        c for c in CSV_HEADER if c != "prev_session_rvol_source"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for sym, uni, now, prev, src, tier in rows:
            row = {
                "symbol": sym, "universe": uni, "close": "10.00",
                "rvol_intraday_live": "0.05",
                "rvol_now": now, "rvol_prev": now, "rvol_at_09_38": "0.04",
                "rvol_trend": "STABLE", "prev_session_rvol": prev,
                "rvol_trend_delta": "0.0000", "rvol_vs_prev_session": "0.0000",
                "session_vol": "500000", "tv_avg10d": "10000000",
                "pm_share_pct": "20.0000", "pm_vintage_drift_pct": "0.0000",
                "prev_session_rvol_source": src, "prev_session_rvol_published": "n/a",
                "denominator_drift_pct": "n/a", "bucket": "RVOL Required",
                "tier": tier, "pm_vol": "125000", "pm_vol_source": "measured_from_nasdaq",
                "data timestamp": "2026-11-12 09:45:00 ET",
            }
            w.writerow([row[c] for c in header])


def write_miscaled_csv(path: str, rows) -> None:
    header = list(CSV_HEADER)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for sym, uni, now, prev, src, tier, live, rprev, trend in rows:
            row = {
                "symbol": sym, "universe": uni, "close": "10.00",
                "rvol_intraday_live": live,
                "rvol_now": now, "rvol_prev": rprev, "rvol_at_09_38": "0.04",
                "rvol_trend": trend, "prev_session_rvol": prev,
                "prev_session_rvol_source": src, "prev_session_rvol_published": "n/a",
                "denominator_drift_pct": "n/a", "bucket": "RVOL Required",
                "tier": tier, "pm_vol": "125000", "pm_vol_source": "measured_from_nasdaq",
                "data timestamp": "2026-11-12 09:45:00 ET",
                "rvol_trend_delta": "0.0000", "rvol_vs_prev_session": "0.0000",
                "session_vol": "500000", "tv_avg10d": "10000000",
                "pm_share_pct": "88.0000", "pm_vintage_drift_pct": "0.0000",
            }
            w.writerow([row[c] for c in header])


def write_md(path: str, rows, compliant: bool) -> None:
    if compliant:
        alerts = ("## Alerts\n\n"
                  "- **FROG** - 1.83x vs 0.92x on the prior session (recomputed on the same "
                  "feed), close 4.10 - crossed UP through the 1.5x bar.\n"
                  "- **LASR** - 1.81x vs 1.50x on the prior session (recomputed on the same "
                  "feed), close 7.20 - crossed UP through the 1.5x bar.\n"
                  "- **FRVO** - 2.61x vs 0.41x on the prior session (recomputed on the same "
                  "feed), close 9.15 - crossed UP through the 1.5x bar.\n\n")
    else:
        alerts = ("## Alerts\n\n"
                  "**none** - and the reason matters. The previous session's CSV does not carry "
                  "today's names, so `prev_session_rvol` is `n/a` on every row and no crossing "
                  "can be proven for any of them.\n\n"
                  "- **ETON** - rvol_now **2.74x** vs rvol_prev 2.76x; prev-session reading n/a, "
                  "so the crossing test starts next session.\n"
                  "- **FROG** - rvol_now **1.83x** vs rvol_prev 2.16x; prev-session reading n/a.\n\n")
    def table(rows_subset):
        return "".join(f"| {s} | {u} | {n} | {p} | {sr or '—'} | {t} |\n"
                       for s, u, n, p, sr, t in (r[:6] for r in rows_subset))

    body = (
        "---\n"
        "date: 2026-11-12\n"
        "cron: 07\n"
        "rvol_alert_threshold: 1.5\n"
        "universe_source: focus_plus_wider\n"
        "contract: focus-rvol-alert-v2\n"
        "wider_universe_size: 2\n"
        "wider_universe_source: focus+master+17\n"
        "---\n\n"
        "# Focus RVOL snapshot — 2026-11-12\n\n"
        "## Focus table\n\n"
        "| symbol | universe | rvol_now | prev_session_rvol | prev_session_rvol_source | tier |\n"
        "|---|---|---|---|---|---|\n"
        + table([r for r in rows if r[1] == "focus"])
        + "\n## Wider universe\n\n"
        "| symbol | universe | rvol_now | prev_session_rvol | prev_session_rvol_source | tier |\n"
        "|---|---|---|---|---|---|\n"
        + table([r for r in rows if r[1] == "wider"])
        + ("\n### Tier ordering\n\n"
           "Tier ordering: the tiers rank the MEASUREMENT, not the outcome. Measured over "
           "53 sessions this book's own tiers gave NEAR MISS +1.73% (60.5% winners) against "
           "ALERT -1.40% at T+5.\n" if compliant else "")
        + "\n### Counts\n\n"
        "- universe size: " + str(len(rows)) + "\n"
        "- Required count: 7\n"
        "- alert count: " + ("3" if compliant else "0") + "\n"
        "- crossings: " + ("3" if compliant else "0") + "\n\n"
        + alerts
        + "## Method\n\n"
        "Baseline provenance: prior readings recomputed on the same feed with the identical "
        "formula and the same denominator as today's reading.\n"
        "`prev_session_rvol_source` is published on every row.\n"
    )
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)


def run_checker(md: str, csvp: str) -> tuple[int, str]:
    r = subprocess.run([sys.executable, CHECKER, "--md", md, "--csv", csvp],
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def main() -> None:
    failures = []

    with tempfile.TemporaryDirectory() as tmp:
        # ---- the compliant shape must PASS
        md = os.path.join(tmp, "ok.md"); cp = os.path.join(tmp, "ok.csv")
        write_csv(cp, COMPLIANT, with_source=True)
        write_md(md, COMPLIANT, compliant=True)
        rc, out = run_checker(md, cp)
        if rc != 0:
            failures.append(f"the COMPLIANT artifact was rejected (exit {rc}):\n{out}")
        else:
            print("  ok   compliant artifact -> CONTRACT OK")

        # ---- a v2 board that does NOT publish the tier ordering must FAIL on C10
        md = os.path.join(tmp, "notier.md"); cp = os.path.join(tmp, "notier.csv")
        write_csv(cp, COMPLIANT, with_source=True)
        write_md(md, COMPLIANT, compliant=True)
        body = open(md, encoding="utf-8").read()
        body = "\n".join(ln for ln in body.split("\n") if "Tier ordering:" not in ln)
        open(md, "w", encoding="utf-8").write(body)
        rc, out = run_checker(md, cp)
        if rc == 0:
            failures.append("a v2 artifact without the tier ordering PASSED - the rule is a no-op")
        elif "[C10]" not in out:
            failures.append("a v2 artifact without the tier ordering did not trip C10")
        else:
            print("  ok   a v2 artifact without the tier ordering trips C10")

        # ---- the shape that shipped must FAIL, and specifically on the silencing clause
        md = os.path.join(tmp, "bad.md"); cp = os.path.join(tmp, "bad.csv")
        write_csv(cp, BROKEN, with_source=False)
        write_md(md, BROKEN, compliant=False)
        rc, out = run_checker(md, cp)
        if rc == 0:
            failures.append("the BROKEN artifact PASSED — the checker is a no-op")
        else:
            print("  ok   broken artifact -> CONTRACT FAILED")
        if "[C6]" not in out:
            failures.append("the broken artifact did not trip C6 (the alert-silencing clause)")
        else:
            print("  ok   broken artifact trips C6 (the alert-silencing clause)")

        # ---- the shape the ENGINE shipped on 2026-11-12 must FAIL on C18/C19/C20
        md = os.path.join(tmp, "miscaled.md"); cp = os.path.join(tmp, "miscaled.csv")
        write_miscaled_csv(cp, MISCALED)
        write_md(md, MISCALED, compliant=True)
        rc, out = run_checker(md, cp)
        if rc == 0:
            failures.append("the MISCALED artifact PASSED - the checker is a no-op on the "
                            "mis-scaled raw ratio")
        else:
            print("  ok   miscaled artifact -> CONTRACT FAILED")
        for clause in ("[C18]", "[C19]", "[C20]", "[C21]"):
            if clause not in out:
                failures.append(f"the miscaled artifact did not trip {clause}")
            else:
                print(f"  ok   miscaled artifact trips {clause}")

    if failures:
        print("\nTEST FAILED:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    print("\nTEST OK — the checker passes a compliant artifact and fails the broken one.")
    sys.exit(0)


if __name__ == "__main__":
    main()
