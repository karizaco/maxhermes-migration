#!/usr/bin/env python3
"""Regression test for cron #09's sweep pipeline - the setup-cohort sentinel
and the house scan line.

Defect 1 (measured on the 2026-12-14 18:30 ET fire): the setup-cohort
renderer built its tuples as

    _setup.append((_am if _am is not None else 1e9, _sym, _am))

and then unpacked them as

    for _am, _sym, _am2 in _setup
    ... (" (%+.1f%% already moved)" % _am) if _am is not None else ""

so the rendered line printed the SORT KEY (1e9) instead of the value. Every
row whose `already_moved_pct` was missing - i.e. every fresh-book-only row,
which is the majority of them - was published as

    `ACAD` (+1000000000.0% already moved)

A published number that is not a move. The list is the one the artifact calls
"the names the November audit found that still had move left", so a sentinel
in it is a sentinel in the ACTIONABLE list, not a cosmetic footnote.

Defect 2: the house DELIVERY format in `cloud-prompts/_shared/PROMPT-BLOCKS.md`
requires the scan line - `**OK · {subject} · {caveat}**` - to be the first line
of the narrative artifact after its H1 title, but cron #09's renderer had no
slot for it, so cron #09's artifacts never carried one while cron #10's did.

Run:  python3 tools/test_sweep_pipeline_setup_cohort.py
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PIPELINE = REPO / "tools" / "sweep_pipeline.py"

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))


def load_pipeline():
    spec = importlib.util.spec_from_file_location("sweep_pipeline_sc", PIPELINE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _breadth_stub() -> dict:
    return {
        "universe": {"count": 10, "total_count": 10, "filter": "f"},
        "breadth_pct_20dma": 50.0, "breadth_pct_50dma": 50.0,
        "breadth_pct_200dma": 50.0, "above20": 5, "above50": 5, "above200": 5,
        "breadth_divergence_pp": 0.0, "divergence_band": "MATCHED",
        "index_etfs_above_20dma_pct": 50.0, "index_etfs_above_50dma_pct": 50.0,
        "vix": {"vix": 15.0, "vix3m": 16.0, "vix_prev_close": 14.5,
                "vix3m_prev_close": 15.5, "vix_change_pct": 3.45,
                "vix3m_change_pct": 3.23, "quote_time": "2026-12-14T16:15:00",
                "source": "s", "pulls": 2, "gap_seconds": 5, "stable": True},
        "index_etfs": {
            s: {"close": 1, "change": 0, "sma20": 1, "sma50": 1, "sma200": 1,
                "atr": 1, "atr_pct": 1, "vs_sma20_pct": 0, "vs_sma50_pct": 0,
                "vs_sma200_pct": 0, "above_sma20": True, "above_sma50": True}
            for s in ("SPY", "QQQ", "RSP", "IWM", "QQQE")
        },
        "move_distribution": {"ge_5": 1, "2_to_5": 1, "0_to_2": 1, "-2_to_0": 1, "-5_to_-2": 1, "le_-5": 1}, "industry_breadth": [], "movers": [],
        "t1_crosscheck": [], "advancing": 1, "declining": 1, "unchanged": 0,
        "ad_ratio": 1.0, "ad_net": 0, "median_chg": 0.0, "mean_chg": 0.0,
    }


def _results_stub() -> dict:
    return {
        "candidates": [], "counts": {"candidates": 0, "focus": 0, "tier_a": 0},
        "focus": [], "tier_a": [], "tier_a_fresh": [], "tier_a_extended": [],
        "regime": {"size_cut_pct": 0, "uncertainty": False, "late_cycle": False,
                   "breadth_pct_spx": 50.0, "index_below_20sma": False,
                   "vix": 15.0, "vix3m": 16.0,
                   "atr_extensions": {"SPY": {"extension_pct": 0.0}}},
        "screen_coverage": {"A_stockbee_4pct": {"rows_passing": 1, "rows_kept": 1}},
        "fresh_branches": {}, "fresh_data_as_of": "2026-12-14",
        "t1_data_as_of": "2026-12-11", "short_candidates": [],
        "long_reversal_candidates": [], "theme_names": [], "theme_buckets": {},
        "theme_top": [],
    }


def main() -> int:
    sp = load_pipeline()

    # --- 1: a setup row with a MISSING already_moved_pct must not print a
    #        number, and a setup row WITH a value must print that value.
    csv_rows = {
        "NOSENT": {"origin_class": "setup+momentum", "n_stylists": "2",
                   "already_moved_pct": None},
        "HASVAL": {"origin_class": "setup+momentum", "n_stylists": "2",
                   "already_moved_pct": -5.5},
    }
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "daily-sweep.md"
        try:
            sp.render_daily_sweep_md(
                out, _results_stub(), _breadth_stub(),
                {"weekday": "Monday", "date_long": "14 December 2026",
                 "fire_time_et": "2026-12-14 18:30 ET",
                 "scan_line": "**DEGRADED 1 · subject · caveat**",
                 "tldr": "- tldr", "tier_a_notes": "- tier", "focus_notes": "- focus",
                 "theme_note": "- theme", "source_health_block": "| a | b |",
                 "method_block": "method"},
                csv_rows, {}, {}, {}, "2026-12-14", "2026-12-11",
                {"A_stockbee_4pct": {"rows_passing": 1, "rows_kept": 1}},
            )
            text = out.read_text(encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 - the point of the test
            text = ""
            check("the renderer ran", False, "%s: %s" % (type(exc).__name__, exc))

    check("the artifact was rendered", bool(text))
    check("no 1e9 sentinel is published anywhere",
          "1000000000" not in text,
          "found the sentinel in the rendered artifact")
    check("a missing already_moved_pct prints the name with NO number",
          "`NOSENT`" in text and "NOSENT` (+" not in text)
    check("a present already_moved_pct still prints its value",
          "HASVAL` (-5.5% already moved)" in text)

    # --- 2: the house scan line sits directly under the H1 title.
    lines = text.splitlines()
    h1 = next((i for i, ln in enumerate(lines) if ln.startswith("# ")), None)
    check("the artifact has an H1 title", h1 is not None)
    if h1 is not None:
        after = [ln for ln in lines[h1 + 1:h1 + 4] if ln.strip()]
        check("the scan line is the first line after the H1 title",
              bool(after) and after[0].startswith("**DEGRADED 1 ·"),
              after[0][:60] if after else "(nothing after the title)")

    # --- 3: the breadth artifact carries the scan line too.
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "breadth.md"
        try:
            sp.render_breadth_md(
                out, _breadth_stub(), _results_stub(),
                {"weekday": "Monday", "date_long": "14 December 2026",
                 "fire_time_et": "2026-12-14 18:30 ET",
                 "scan_line": "**DEGRADED 1 · subject · caveat**",
                 "headline": "- headline", "flags_block": "- flag",
                 "method_block": "method"},
                "2026-12-14", "2026-12-11",
            )
            btext = out.read_text(encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 - the point of the test
            btext = ""
            check("the breadth renderer ran", False,
                  "%s: %s" % (type(exc).__name__, exc))
    blines = btext.splitlines()
    bh1 = next((i for i, ln in enumerate(blines) if ln.startswith("# ")), None)
    check("the breadth artifact has an H1 title", bh1 is not None)
    if bh1 is not None:
        after = [ln for ln in blines[bh1 + 1:bh1 + 4] if ln.strip()]
        check("the breadth scan line is the first line after the H1 title",
              bool(after) and after[0].startswith("**DEGRADED 1 ·"),
              after[0][:60] if after else "(nothing after the title)")

    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print("  %s  %s%s" % ("PASS" if ok else "FAIL", name,
                              ("  (%s)" % detail) if detail else ""))
    print("%d/%d checks passed" % (len(results) - len(failed), len(results)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
