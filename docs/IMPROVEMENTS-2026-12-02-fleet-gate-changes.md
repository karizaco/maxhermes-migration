# IMPROVEMENTS — 2026-12-02: the eight approved changes across #07, #08, #09, #15, #16, #17, #92

- **Date:** 2026-12-02
- **Scope:** the eight changes approved from `docs/GATE-AUDIT-fleet-november-2026.md` —
  #09 (short book, tier split, the empty `m2` column), #17 (the fade), #07 (the near-miss tier),
  #15 (the move column and the US-returnable set), #92 (the slot and the price anchor), #16 (the
  bias headline). #08 was fixed earlier the same day (see the companion document).
- **Evidence base:** 53 sessions (2026-09-16 → 2026-11-30), entered at each routine's own
  tradeable price, scored against SPY over the identical window.
- **Status:** implemented, tested. Every rule below is now also asserted by that routine's own
  checker — a rule that is not checked is not a rule.

---

## 1. #09 — the short book is now a first-class screen, and the tier split is published

- `short-candidates.csv` / `long-reversal-candidates.csv` gain **`signal_date`** (the row's own
  data date — the folder date is the PUBLICATION date and these books carry mixed vintages),
  **`entry`** (the next session's open), **`stop_level`** (the reversal day's close) and
  **`already_moved_pct`** (the 5-session move the name had already made).
- The markdown carries a new section, **"The short book — a first-class screen (entry, stop,
  invalidation)"**, with the entry rule, the stop rule and the measured edge (**+3.28% vs SPY
  at T+5, 71.5% winners, t=+7.86**) and the caveat that the book is a momentum cohort whose
  edge comes from the reversal day already being in the price.
- `origin_class` (setup / momentum / setup+momentum / other) and `already_moved_pct` are on every
  row of `tier-a.csv`, `focus.csv` and `master.csv`, and the "How to read this book" section
  publishes the book's origin-class composition, the already-moved median and the **setup cohort
  of the FOCUS book as an actionable list, least-run first**.
- **The empty `m2_10d_move_pct` is filled at the source:** the screen's `hist` CTE now carries
  `close_10d_ago` and the E/F branches compute a real 10-session move instead of `NULL AS m2`.
  (Note the column is NOT one metric across branches — the D branch's `m2` is a volume ratio —
  so the fix is applied to the branches that publish the column, the E/F ones.)

## 2. #17 — the board must say what a 5-day hold on it is expected to do

`in-play-artifact-v4` adds a required line beginning **`5-day expectation:`**. The tiers rank
**movement, not quality**: measured over 53 sessions, at the pre-close slot TECH_WATCH (−2.05%)
beat Tier A (−3.45%) and Soft-A (−4.01%) at T+5, and at 09:50 Tier A (−2.57%) lost to TECH_WATCH
(−0.25%). The checker fails a v4 board without the line; v1–v3 boards are grandfathered.

## 3. #07 — the tiers rank the measurement, not the outcome

The skill already required the near misses and the trend column; what was missing is that the
**tier ladder reads like a quality ranking and is not one**: over 53 sessions this book's own
tiers gave **NEAR MISS +1.73% (60.5% winners) > WATCH −1.70% > ALERT −1.40%** at T+5. A v2 board
must publish a line beginning **`Tier ordering:`** carrying those numbers, and the artifact now
carries a contract marker (`focus-rvol-alert-v2`) so a board published under the old wording is
grandfathered rather than failed.

## 4. #15 — the move column is named for what it is, and the US-returnable set is stated

- The move column is renamed **`prior sess %`** (it was `change %` in the US table and `Chg %` in
  the settled table). It is the move of the REFERENCE session: measured on 2026-11-13, VIR read
  `Close 12.12, Chg % -7.69` against `Ref close 13.13` while the live number was `Pre-mkt %
  -16.67` — a reader who takes the column as today's move double-counts a return that already
  happened.
- The artifact must say **which rows are US-RETURNABLE**. The EU/UK rows are a mid-session LIVE
  snapshot at 08:00 ET (the EU/UK session closes at 11:30 ET in winter) and the ASX/APAC rows are
  closed-session rows; measured over the November runs the foreign rows read −4.25% at T+5
  against −0.78% for the US-tradeable rows.
- Both rules are gated on the artifact's own session date (2026-12-02 or later), so a historical
  board is never judged retroactively — the same pattern the routine already uses for its
  pipeline-version gates. `tools/test_reaction_contract.py` proves both bite (33 checks pass).

## 5. #92 — the slot and what the price is anchored to

Every tape row now carries **`slot`** and **`price_anchor`**. The 09:50 checkpoint runs after the
scanner has rolled `close` to the live regular-session price, which FREEZES `premarket_change`
and `premarket_close` at the **09:30 print** — so the 09:50 tape's price and pct are a 09:30
print, not a 09:50 print, and a reader who does not know that reads a stale price as a live one.
The checker asserts the capture publishes both fields.

## 6. #16 — the bias tag is the headline

The headline now opens with the **bias tag** and says what the book is: **it ranks unusual FLOW,
not direction**. Measured over the November runs the call side and the put side both fell
(−4.28% at T+5 vs SPY, n=141), so the direction has to come from the bias tag, not from the
table. Marker `RELVOL_SCREEN_V1` → `V2` (the engine rev stays at 2: the deployed prompt's ladder
demands `ENGINE_REV=2` literally, which is exactly why the file carries a second marker). The
checker enforces the headline from 2026-12-02.

## 7. Two pre-existing test failures, fixed on the way

- `tools/test_preopen_capture_anchor.py` and `tools/test_preopen_capture_coverage.py` had been
  failing since the capture's `resolve_catalysts` grew a `pool_caps` argument (2026-11-30): the
  stubs took fewer arguments, so both suites died before their first assertion. Fixed.
- `tools/test_reaction_contract.py` and `tools/test_reaction_earnings_tier.py` still report one
  failure each — **"the scanner file could not be found"** — because the reactions PIPELINE is
  not in this repository and the suites expect it through the `REACTION_SCANNER` environment
  variable. That failure is identical on pristine `origin/main` (measured), so it is an
  environment gap, not a regression; the 33 checks that do run pass.

## 8. Tests

20 suites PASS: the six #08 suites, the four #09 sweep suites, the screen's smoke test and SQL
lint, #17, #07, #16 and the seven #92 suites. The two #15 suites fail only on the scanner-file
gap above (pre-existing).

## 9. Note for the next reader

The v5 Bonde gate now **rejects the published 2026-12-01 artifact** ("superseded contract marker
bonde-artifact-v4") — that is the fail-closed behaviour, not a breakage. The published artifact
is left as the historical record of a live 15:55 read under the rules then in force; the first
v5 board is the 2026-12-02 fire.
