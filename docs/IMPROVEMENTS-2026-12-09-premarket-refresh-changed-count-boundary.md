# IMPROVEMENTS — 2026-12-09: cron #26b's changed-since count is computed on the PUBLISHED gap

- **Date:** 2026-12-09
- **Scope:** `tools/premarket_refresh_build.py` — one comparison, applied in four places.
  No change to the artifact's shape, no name dropped, de-ranked or excluded, no threshold
  moved. The `0.2pp` definition is untouched; only the value it is applied to is corrected.
- **Evidence base:** the 2026-12-09 09:20 ET fire of cron #26b (US pre-market refresh).
  The builder declared **200** changed names; the contract checker recomputed **198** from
  the artifact's own published CSV; the gap of 2 is outside the checker's `±1` tolerance,
  so the contract gate failed and the push was blocked.
- **Status:** implemented, tested. The builder's suite is **51 passed / 0 failed**. The new
  case is a fault-injection test: with the fix reverted it reports
  `declared '3', recomputed 1` and fails.

---

## 0. The finding

`changes_since_morning` is defined by the procedure as "the number of names present in BOTH
the live screen and the morning CSV whose gap moved by **more than 0.2 percentage points**",
and it is defined that way in the front matter so the auditor can check it. The checker
recomputes it from the two published CSVs. The builder computed it from something else.

The builder compared the **raw scanner float** (`premarket_change`) against the threshold,
while the artifact **publishes** the 2dp value (`premarket_change_pct`, written as
`"%.2f"`). On a name whose raw gap sits a hair above a 2dp boundary, the raw delta and the
published delta disagree about which side of 0.2pp they fall on.

Two names sat exactly on that boundary on 2026-12-09:

| name | morning gap | refresh gap (published) | raw delta | published delta |
|---|---|---|---|---|
| MOD | +23.87% | +23.67% | 0.20084pp | **0.20pp** |
| BHVN | +2.87% | +3.07% | 0.20477pp | **0.20pp** |

Both published deltas are exactly 0.20pp — **not** "more than 0.2pp". The builder counted
both; the checker, reading the file's own numbers, did not.

That is the defect in one line: **the declared count could not be reproduced from the
artifact's own published numbers.** A reader recomputing it from the table gets 198, and the
front matter says 200.

## 1. Why the checker did not simply forgive it

The checker's tolerance is `abs(declared - recomputed) <= 1`. One boundary name is absorbed
by that, which is presumably why it is there. **Two** are not, and two is the common case:
every name whose 2dp rounding lands on a `.xx0`/`.xx5` boundary is a candidate, and on a
476-row band with 379 names in common, two is not a freak accident. This will recur on any
fire whose tape has two such names — so the fix belongs in the builder, not in a wider
tolerance.

## 2. The fix

One helper, used in all four places the threshold is applied:

```python
def pub_gap(g):
    """The gap as this artifact PUBLISHES it - 2 dp, like the CSV's `premarket_change_pct`."""
    return float("%.2f" % g)
```

| site | what it drives |
|---|---|
| the `moved` list | the `changes_since_morning` front-matter count **and** the "What changed" table |
| the `setup_moves` list | the "Of the morning brief's published setups" table |
| the verdict's `widened` / `narrowed` counters | the §4 Verdict sentence, on each side |

The artifact now declares 198, the checker recomputes 198, and the file's own table
agrees with its own front matter.

## 3. The marker moves

A shape change moves its marker so a cached OLD copy can never win and write the OLD shape.
This is not a shape change, but it IS a behaviour change, and the marker is the only thing
that lets the run-time fetch reject a stale CDN copy of the pre-fix builder — the same
stale-copy hazard the marker was introduced for.

| routine | what | before | after |
|---|---|---|---|
| #26b | the builder's capability marker | `premarket-refresh-build-v8` | `premarket-refresh-build-v9` |

`cloud-prompts/_shared/premarket-refresh.md` — the run-time fetched procedure — fetches the
builder by that marker, so the marker move and the procedure edit ship **together**: the
next 09:20 ET fire demands v9 and rejects a stale v8. `v8` stays defined in the builder so
the version history stays readable, exactly as v3–v7 do.

The **checker's** marker (`premarket-refresh-v5`) does **not** move: its rules did not change,
it was already right, and it was the builder that was wrong.

## 4. The test

`tools/test_premarket_refresh_build.py` gains a fault-injection case with three names: two
on the boundary (raw deltas just over 0.2pp, published deltas exactly 0.20pp) and one that
genuinely moved (published delta 0.40pp). The raw values are chosen so the float arithmetic
is deterministic — a value whose published delta lands just below 0.2 is the whole point of
the case, and it must not depend on which way a rounding error falls.

It asserts three things:

1. the REAL contract checker passes on the build;
2. the declared count equals the count recomputed from the published CSVs;
3. only the genuine mover counts — the two boundary names do not.

With the fix reverted, the same case reports `declared '3', recomputed 1` and the suite
fails. That is the shape of the defect the 2026-12-09 fire hit, caught before the push
rather than after it.

## 5. What was NOT changed

- The `0.2pp` threshold, and the procedure's definition of `changes_since_morning`.
- The artifact's skeleton, the front-matter keys, the CSV header, or any table's columns.
- The gate (`session_state.py`) and the checker — neither had a defect.
- No name was dropped, de-ranked or excluded, and no gap was re-thresholded: the two
  boundary names are still published in the "What changed" table, with their true
  `-0.20pp` and `+0.20pp` deltas. They are simply not counted as having moved by **more
  than** 0.2pp, which is what the procedure says and what the published numbers show.