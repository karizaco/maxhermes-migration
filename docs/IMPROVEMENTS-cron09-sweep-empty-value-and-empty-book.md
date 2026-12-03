# IMPROVEMENTS - cron #09: a missing value crashed the sweep render, and an empty book failed the check

Measured on the **2026-12-03 18:30 ET** fire of cron #09 (`stock-screener-daily-sweep-18:30`).
Both defects were found on the run itself; the artifact was published only after they were fixed,
and both fixes carry a fault-injection test.

## 1. A MISSING value crashed the render - the fire produced NO artifact

**Symptom.** Phase 1 of `tools/sweep_two_pass.py` completed the whole fetch (the fresh book, the
eleven shibui branches, CANSLIM, the enrichment, the overlay, the breadth read) and then died in
the render stage:

```
File "tools/sweep_pipeline.py", line 1681, in render_daily_sweep_md
    _moved = [float(_r["already_moved_pct"]) for _r in (csv_rows or {}).values()
ValueError: could not convert string to float: ''
```

**Two causes, one visible.**

* **The renderer.** `build_csv_rows()` wrote `"already_moved_pct": _num(screen_chg)`, and
  `_num(None)` returns `""`. The renderer then did `float(_r["already_moved_pct"])` behind only an
  `is not None` guard - so `""` passed the guard and raised. A missing value and an empty string
  are different things, and the guard tested for the wrong one.
* **The data.** 153 of the 943 final candidates had **no enrichment row at all**. The enrichment
  pass covered `set(sweep_candidates) | theme_pool` - 838 symbols - but the final book also
  contains the TV-breakout names, the CANSLIM names and the fresh-only names, which were never
  in the enrichment's symbol set. Those 153 rows had no `close_t1` / `close_prev`, hence no
  screen-session change, hence a missing `already_moved_pct`.

**Why this class of defect is expensive.** The crash happened AFTER the metered fetch, so the
whole bridge allowance was spent and nothing was published. The crash is also invisible in the
artifact: it is a `float()` on an empty cell, which a reader would call "no data" - not "the run
died".

**Fix.**

1. A missing screen-session change is now `None`, not `""` - the CSV writer already renders `None`
   as an empty cell.
2. The renderer skips a missing or blank value, and the setup-cohort sort treats `""` as missing.
3. `csv_columns()` now publishes `origin_class` and `already_moved_pct`, which `daily-sweep.md`'s
   own prose claims are on every row of `tier-a.csv` / `focus.csv` / `master.csv`. They were in
   the row dict but NOT in the schema, so the published claim did not match the published file.

**The data half.** The enrichment symbol set should cover the FINAL candidate set, not the
sweep+theme set. On this fire the missing 153 rows were re-fetched with the same query
(149 of 153 returned; 4 are warrants/preferred with slashes or dots - `DLR/PL`, `DLR/PK`, `HEI.A`,
`HPE/PC` - that shibui does not carry, and they are published as undisclosed rather than dropped).

## 2. An EMPTY parabolic book failed the checker

**Symptom.** `check_artifact()` failed the run with `long-reversal-candidates.csv has no rows`.

**The book was legitimately empty.** `F_qullamaggie_5d_losers` published `rows_passing: 0`,
`rows_kept: 0`, `consistent: true`. The branch is the Kullamagi parabolic long: a 5-session move
of **-25% to -50%** with `$50M+` of 20-day dollar volume. On the 2026-12-02 screen session no name
in the universe qualified.

**Verified, not assumed.** Loosening the gate from -25% to -5% returned 46 names, the worst of
them **PCVX at -19.47%** - still short of the -25% floor. The same CTE's gainer branch
(`E_qullamaggie_5d_gainers`) returned 39 rows on the same session, so the query was healthy.
AMBA - the name in this book on 2026-11-30, 2026-12-01 and 2026-12-02 - moved **-15.07%** over
five sessions on 2026-12-02 and simply stopped qualifying.

**Why the clause was wrong.** "This CSV must have rows" is a claim about the ARTIFACT; the truth is
in the BRANCH's own coverage. A check that hard-codes a row count fails a good run and passes a
bad one (a truncated book with rows_passing 39 and rows_kept 5 would have satisfied it).

**Fix.** The clause is extracted into `check_parabolic_csvs()` and keys off the branch's own
`rows_passing`:

* rows present -> they must carry `m1_5d_move_pct` (the defining metric), as before;
* no rows and `rows_passing == 0` -> a genuinely empty book, published as such;
* no rows and `rows_passing > 0` -> **REJECTED** - the book was truncated.

## The test

`tools/test_sweep_pipeline_empty_value.py` - 6 checks, offline, no network.

**Fault-injection verified**: against the unpatched pipeline it reports **0/6** (each defect
fails, including the exact `ValueError` the fire died on); against the patched pipeline **6/6**.
A checker that has never observed failing is a claim, not a guard.

## Files

* `tools/sweep_pipeline.py` - the renderer fix, the CSV schema fix, the parabolic clause.
* `tools/test_sweep_pipeline_empty_value.py` - the new fault-injection test.

The existing suites still pass: `test_sweep_pipeline.py` (14), `test_sweep_pipeline_vix.py` (17),
`test_sweep_pipeline_divergence.py` (4), `test_sweep_replay.py` (6),
`test_sweep_engine_pagination.py` (4), `test_daily_sweep_engines.py` (9).
