#!/usr/bin/env python3
"""Regression tests for cron #09's sweep pipeline - a MISSING value and an
EMPTY branch.

Two defects, both measured on the 2026-12-03 18:30 ET fire:

1. build_csv_rows() wrote "already_moved_pct": _num(screen_chg), and
   _num(None) returns "" (an empty string). render_daily_sweep_md() then
   did float(_r["already_moved_pct"]) behind only an "is not None" guard,
   so "" passed the guard and raised
   ValueError: could not convert string to float: ''. The crash killed
   the run AFTER the whole fetch, so the fire produced NO artifact.
   The trigger was a DATA gap: the enrichment pass covered only the
   sweep+theme symbol set (838 names) and never the TV-breakout /
   CANSLIM / fresh-only names, so 153 of the 943 final candidates had no
   enrichment row at all. A missing value must render as missing, not
   crash the render.

2. The checker's parabolic-CSV clause demanded len(rows) > 0
   unconditionally. On 2026-12-03 the parabolic-LONG book was legitimately
   EMPTY: F_qullamaggie_5d_losers published rows_passing: 0 (the worst
   5-session loser was PCVX at -19.47%, short of the -25% floor), and the
   blanket clause failed a run that was otherwise complete. The clause
   must key off the BRANCH's own coverage - and a NON-empty book whose
   branch published rows is still a failure.

The CSV schema was also missing origin_class / already_moved_pct, which
daily-sweep.md's own prose claims are on every row.

Run:  python3 tools/test_sweep_pipeline_empty_value.py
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
    spec = importlib.util.spec_from_file_location("sweep_pipeline_ev", PIPELINE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _candidate(sym: str, origins: list[str]) -> dict:
    return {
        "symbol": sym,
        "origins": origins,
        "fresh_origins": [],
        "stylists": ["stockbee"],
        "n_stylists": 1,
        "source": "fresh",
        "data_as_of": "2026-12-03",
        "extension": {"extended": False},
        "data": {},
        "flags": {},
    }


def main() -> int:
    sp = load_pipeline()

    # ---------------------------------------------------------------- 1
    # A candidate with NO enrichment row must produce a None (not a "")
    # already_moved_pct, and the renderer must survive it.
    res = {
        "candidates": [_candidate("ZZZZ", ["A_stockbee_4pct"])],
        "counts": {"candidates": 1, "focus": 0, "tier_a": 0},
        "focus": [], "tier_a": [], "tier_a_fresh": [], "tier_a_extended": [],
        "regime": {
            "size_cut_pct": 0, "uncertainty": False, "late_cycle": False,
            "breadth_pct_spx": 50.0, "index_below_20sma": False,
            "vix": 15.0, "vix3m": 16.0,
            "atr_extensions": {"SPY": {"extension_pct": 0.0}},
        },
        "screen_coverage": {"A_stockbee_4pct": {"rows_passing": 1, "rows_kept": 1}},
        "fresh_branches": {}, "fresh_data_as_of": "2026-12-03",
        "t1_data_as_of": "2026-12-02",
        "short_candidates": [], "long_reversal_candidates": [],
        "theme_names": [], "theme_buckets": {}, "theme_top": [],
    }
    rows = sp.build_csv_rows(res, {}, {}, {}, {}, "2026-12-03", "2026-12-02")
    am = rows["ZZZZ"].get("already_moved_pct")
    check("a candidate with no enrichment row yields a None already_moved_pct",
          am is None, "got %r" % (am,))

    # and the renderer must not raise on it
    rendered = {"ok": False}
    try:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "daily-sweep.md"
            sp.render_daily_sweep_md(
                out, res,
                {
                    "universe": {"count": 10, "total_count": 10, "filter": "f"},
                    "breadth_pct_20dma": 50.0, "breadth_pct_50dma": 50.0,
                    "breadth_pct_200dma": 50.0, "above20": 5, "above50": 5,
                    "above200": 5, "breadth_divergence_pp": 0.0,
                    "divergence_band": "MATCHED", "index_etfs_above_20dma_pct": 50.0,
                    "index_etfs_above_50dma_pct": 50.0,
                    "vix": {"vix": 15.0, "vix3m": 16.0,
                            "vix_prev_close": 14.5, "vix3m_prev_close": 15.5,
                            "vix_change_pct": 3.45, "vix3m_change_pct": 3.23,
                            "quote_time": "2026-12-03T16:15:00",
                            "source": "s", "pulls": 2, "gap_seconds": 5,
                            "stable": True},
                    "index_etfs": {
                        s: {"close": 1, "change": 0, "sma20": 1, "sma50": 1,
                            "sma200": 1, "atr": 1, "atr_pct": 1,
                            "vs_sma20_pct": 0, "vs_sma50_pct": 0,
                            "vs_sma200_pct": 0, "above_sma20": True,
                            "above_sma50": True}
                        for s in ("SPY", "QQQ", "RSP", "IWM", "QQQE")
                    },
                    "move_distribution": {}, "industry_breadth": [],
                    "movers": [], "t1_crosscheck": [],
                    "advancing": 1, "declining": 1, "unchanged": 0,
                    "ad_ratio": 1.0, "ad_net": 0, "median_chg": 0.0,
                    "mean_chg": 0.0,
                },
                {}, rows, {}, {}, {}, "2026-12-03", "2026-12-02",
                {"A_stockbee_4pct": {"rows_passing": 1, "rows_kept": 1}},
            )
            rendered = {"ok": out.exists()}
    except Exception as exc:  # noqa: BLE001 - the point of the test
        rendered = {"ok": False, "err": "%s: %s" % (type(exc).__name__, exc)}
    check("the renderer survives a missing already_moved_pct",
          rendered.get("ok"), rendered.get("err", ""))

    # ---------------------------------------------------------------- 2
    # The CSV schema must carry the columns the artifact's prose claims.
    cols = sp.csv_columns("2026-12-03", "2026-12-02")
    check("csv_columns publishes origin_class", "origin_class" in cols)
    check("csv_columns publishes already_moved_pct", "already_moved_pct" in cols)

    # ---------------------------------------------------------------- 3
    # The checker must accept an EMPTY parabolic book when the branch
    # published rows_passing == 0, and must still reject an empty book
    # whose branch DID publish rows.
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "x"
        out.mkdir()

        def write_csv(name: str, n: int) -> None:
            cols2 = ["symbol", "origin", "m1_5d_move_pct"]
            with open(out / name, "w", encoding="utf-8") as fh:
                fh.write(",".join(cols2) + "\n")
                for i in range(n):
                    fh.write("SYM%d,qullamaggie_5d_losers,-30.0\n" % i)

        write_csv("short-candidates.csv", 1)
        write_csv("long-reversal-candidates.csv", 0)

        base = {
            "candidates": [], "counts": {"candidates": 0, "focus": 0, "tier_a": 0},
            "focus": [], "tier_a": [], "tier_a_fresh": [], "tier_a_extended": [],
            "regime": {"size_cut_pct": 0, "uncertainty": False, "late_cycle": False,
                       "breadth_pct_spx": 50.0, "index_below_20sma": False,
                       "vix": 15.0, "vix3m": 16.0,
                       "atr_extensions": {"SPY": {"extension_pct": 0.0}}},
            "fresh_data_as_of": "2026-12-03", "t1_data_as_of": "2026-12-02",
            "fresh_branches": {},
            "screen_coverage": {
                "E_qullamaggie_5d_gainers": {"rows_passing": 1, "rows_kept": 1},
                "F_qullamaggie_5d_losers": {"rows_passing": 0, "rows_kept": 0},
            },
        }
        def run_check() -> list[str]:
            # The helper is the unit under test. On an UNPATCHED pipeline it
            # does not exist, and that IS the defect: the old clause demanded
            # rows unconditionally, with no way to read the branch's own
            # coverage. Report it as a failure instead of raising.
            fn = getattr(sp, "check_parabolic_csvs", None)
            if fn is None:
                return ["check_parabolic_csvs is missing - the parabolic "
                        "clause cannot key off the branch's own coverage"]
            return fn(out, base)

        fails = run_check()
        check("an empty parabolic book with rows_passing == 0 is accepted",
              not fails, "; ".join(fails))

        # now the branch DID publish rows, and the book is empty -> must fail
        base["screen_coverage"]["F_qullamaggie_5d_losers"] = {
            "rows_passing": 7, "rows_kept": 0}
        fails = [f for f in run_check() if "no rows" in f]
        check("an empty parabolic book with rows_passing > 0 is REJECTED",
              bool(fails), "; ".join(fails))

    # ---------------------------------------------------------------- report
    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print("  %s  %s%s" % ("PASS" if ok else "FAIL", name,
                              ("  (%s)" % detail) if detail else ""))
    print("%d/%d checks passed" % (len(results) - len(failed), len(results)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
