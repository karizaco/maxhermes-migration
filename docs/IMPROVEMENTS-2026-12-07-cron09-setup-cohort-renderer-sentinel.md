# IMPROVEMENTS — 2026-12-07 — cron #09 setup-cohort renderer prints a sort sentinel

Routine: cron #09 `stock-screener-daily-sweep-18:30` (end-of-day sweep, 18:30 ET).
Fire: 2026-12-07 18:30:01 ET, `stall_min: 0`, artifact `daily-screens/2026-12-07/daily-sweep.md`.

## The defect

`tools/sweep_pipeline.py`, the "how to read this book" section, builds the SETUP-cohort list:

```python
_setup.append((_am if _am is not None else 1e9, _sym, _am))   # (sort key, symbol, value)
_setup.sort()
...
", ".join("`%s`%s" % (_sym, (" (%+.1f%% already moved)" % _am) if _am is not None else "")
              for _am, _sym, _am2 in _setup)
```

The tuple's FIRST element is a **sort sentinel** (`1e9`) for a candidate that has no
`already_moved_pct`; the THIRD element (`_am2`) carries the real value. The generator
unpacks the tuple into `_am, _sym, _am2` and then formats `_am` — the sort key — while the
guard `if _am is not None` tests the same sentinel and is therefore always true.

Measured on the 2026-12-07 book: **23 setup-cohort names** were published as
`+1000000000.0% already moved`. The names have **no** `already_moved_pct` at all
(`DASH`, `DXCM`, `ECO`, `SHOP`, `MAT`, `IDT`, `SM`, `LPG`, `LZ`, `ZLAB`, `BBNX`, …).

A number that is wrong by 10 orders of magnitude, printed in the artifact's prose, is the
worst kind of defect in this fleet: it is not a missing value, it is a false value.

## The second defect in the same line

The heading says **"The setup cohort in the FOCUS book"**, but the loop iterates the MASTER
CSV filtered to `n_stylists >= 2`. The FOCUS book is the 12-name cap of that set. The list
publishes 123 names — a reader looking for the 12-name Focus book finds a 123-name list
under a heading that promises 12.

## The fix

Two lines, both in the same block:

```python
# value, not sort key — and omit the parenthetical when there is no value
", ".join("`%s`%s" % (_sym, (" (%+.1f%% already moved)" % _am2) if _am2 is not None else "")
              for _am, _sym, _am2 in _setup)

# heading names the population the loop actually iterates
"**The setup cohort of the master book** (a setup screen fired, 2+ stylists; least-run first
 - the FOCUS book is the 12-name cap of this set): "
```

## What was done on the 2026-12-07 fire

The fetched copy of `tools/sweep_pipeline.py` was patched locally and the artifact was
re-rendered from the SAME persisted pass-1 data (no refetch, no metered bridge call
re-spent), then re-checked: `CHECK OK`. The upstream file on `main` is UNCHANGED, so the
defect returns on the next fire until this is fixed there.

The per-row CSV column `already_moved_pct` was never wrong — it is empty for those 23 rows.
Only the artifact's PROSE misprinted it.

## Notes for whoever fixes it upstream

- A rendering-only change does not affect the fetch contract, but the fleet's rule is that a
  stale CDN copy must not be distinguishable from a current one. Bumping
  `SWEEP_PIPELINE_V4` to `SWEEP_PIPELINE_V5` would make the two builds distinguishable;
  the fetch ladder in `cloud-prompts/skills/stock-screener-suite/SKILL.md` §4.5.5 would
  then need its marker updated in the same commit.
- A regression check belongs in `tools/test_sweep_pipeline_vix.py` (or a sibling): render
  a candidate list containing one row with a missing `already_moved_pct` and assert that no
  rendered line contains a magnitude above 10000%.
