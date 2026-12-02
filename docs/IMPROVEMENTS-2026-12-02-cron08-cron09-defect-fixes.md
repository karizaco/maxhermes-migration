# IMPROVEMENTS — 2026-12-02: the defect fixes for cron #08 and cron #09, and what is still open

- **Date:** 2026-12-02
- **Scope:** cron #08 `pre-market-gapper` and cron #09 `stock-screener-daily-sweep-18:30`.
- **Evidence base:** `docs/GATE-AUDIT-fleet-november-2026.md` — every published November book
  of the fleet, entered at the routine's own tradeable price and scored against SPY over the
  identical window, on a market-wide OHLCV panel from 2026-08-17 to 2026-12-01.
- **Status:** cron #08 and cron #09 fixed and tested. **No other routine was changed** — the
  remaining fixes are listed in §4 with the exact change each needs.

---

## 1. cron #08 — four defect fixes, plus a dead test suite revived

### 1.1 The setup verdict no longer mislabels a name that moved (2026-11-24 finding, never implemented)

`docs/IMPROVEMENTS-2026-11-24-cron08-setup-verdict-mislabels-a-mover.md` specified this fix on
2026-11-24 and it was never applied. The renderer chose the setup phrase from the STYLIST COUNT
alone, so a name that fell 5.35% was described as having "gone nowhere" — while the same
artifact listed it in its own 4-8% ladder band. Implemented exactly as that document specified:
the phrase is now a function of the name's own published gap, with the stylist count kept as a
quality adjective, and the direction carried so a -5.35% cannot be read as a +5.35%.

```python
def setup_verdict(r):
    g = abs(r["_gap"]) if r["_gap"] is not None else 0.0
    quality = "good" if len(r["_stylists"]) >= 3 else "decent"
    if g >= GAP_TRIGGER_PCT:
        return "%s setup that moved hard — %s, at the bar" % (quality, pct(r["_gap"]))
    if g < 0.5:
        return "%s setup that never moved" % quality
    return "%s setup that went nowhere" % quality
```

The CHECKER now asserts it: a name whose published gap is at or beyond the 4% bar may not carry
"went nowhere" or "never moved", and must say it moved hard.

### 1.2 The contested reference close is now surfaced (measured: 11 of 12 rows on 2026-11-25)

When two sources disagree on the reference close the gap itself moves — by up to **+5.61pp** on
2026-11-25 (APLD −4.75% → +0.87%). The conflict was in the CSV's `ref_close_source` and
nowhere else. The TL;DR caveat line now counts the conflicted rows and names them.

### 1.3 The 4% gap is not the gate — the size gate is (measured: 7 of 12 names on 2026-11-25)

On 2026-11-25, seven names printed a gap of 4% or more and were still published as
BORDERLINE_THIN — SMTC −6.18% on **one** executed share. The caveat line now says so and
names the size floor (>= 50,000 pre-market shares AND >= 25 executed shares).

### 1.4 The board's headline statistic is not a hold — it says so now

The ladder reports the gap-to-CLOSE move from the REFERENCE CLOSE, i.e. the day the gap landed.
It is not what a buyer at the 09:30 open made. The Method section now states that, and states
that the board publishes no forward return.

### 1.5 A latent production break in the checker

`tools/check_premarket_artifact.py` demanded `tape_lag_min` on EVERY CSV row — but a row whose
verdict is `NO_PRINT` has no print, so the pull cannot produce a tape age for it. A conforming
artifact with a no-print name would have been REJECTED. The rule now exempts `NO_PRINT` rows.
Found by reviving `tools/test_premarket_contract.py`.

### 1.6 The contract test suite had been dead since the renderer split

`tools/test_premarket_contract.py` failed before it reached a single assertion: the stub
returned a bare dict where `_fetch_tv` returns a `(stocks, proxies)` 2-tuple, and the suite
expected the PULL to write the contract CSV — which it has not done since the renderer took
ownership of the contract files on 2026-11-12. The suite now drives the pull AND the renderer,
and checks the RENDERER's markdown (the hand-written fixture is stale and no longer satisfies
the contract). It also repairs the mutation that removed a Flags line by PHRASE — the renderer
words that line differently, so the breach it was meant to catch went undetected.

**Tests:** `test_premarket_contract` (TEST OK — the contract is satisfiable and every breach is
caught), `test_premarket_pipeline`, `test_premarket_intraday_extreme`,
`test_premarket_universe`, `test_premarket_refresh_contract`, `test_premarket_refresh_build` —
all PASS.

**Marker:** `premarket-render-v1` → `premarket-render-v2` in the renderer, in the pull's
expected-renderer marker, in the checker and in the skill's fetch ladder. A cached OLD renderer
must not be able to write the OLD sentences into a future artifact.

## 2. cron #09 — the book now publishes the two numbers that decide the trade

### 2.1 `origin_class` on every row

Splitting the master book by the ORIGIN of the name splits it into a winner and a loser: the
2,444 name-events whose origins include a SETUP screen returned **+3.25% vs SPY at T+5** (65.2%
beat, t=+7.33) while the 1,687 whose origins are momentum-only returned **−3.28%** (36.1% beat,
t=−18.77). The same ordering holds in focus and tier-A. `origin_class` is now on every row of
`tier-a.csv`, `focus.csv` and `master.csv`.

### 2.2 `already_moved_pct` on every row, and a section that says what it means

The predictor is how far the name had ALREADY moved on the screen session: the median tier-A
name had already risen **+12.07%** (84% of the book up; 66 of 81 up more than 4%). The new
`## How to read this book` section publishes the book's origin-class composition, the
already-moved median/mean and the share already up more than 4%, with the measured
consequence — and it states that a row whose `data_date` is older than the screen date is
CARRIED (carried names measured −6.79% at T+5 against −2.06% for fresh ones).

**Markers:** the artifact contract `SWEEP_PIPELINE_V1` → `V2` and the fetch capability
`SWEEP_PIPELINE_V3` → `V4` (with the skill's fetch ladder updated), so a cached OLD pipeline
cannot publish the OLD shape. **Tests:** `test_sweep_pipeline` (14/14), `test_sweep_replay`,
`test_sweep_pipeline_divergence`, `test_sweep_pipeline_vix` — all PASS.

## 3. A defect found while implementing the above

The first cut of the #08 renderer change appended to `caveat_bits` **before** it was
initialised, and the renderer raised `UnboundLocalError` on every fire. The unit suites did not
catch it — only running the real pull→render→check path did. **The renderer is now exercised
end-to-end by `test_premarket_contract.py`**, which is what found it.

## 4. Still open (each needs an operator decision)

| routine | defect | the change it needs |
|---|---|---|
| #15 earnings-reaction-scanner | the `Chg %` column is YESTERDAY's move, and the foreign rows (EU/UK mid-session live, ASX settled) sit in the same return column | rename the column to a prior-session label, split the foreign rows out of the US-returnable set, bump `REACTION_ARTIFACT_V2` → V3 with the checker |
| #17 us-stocks-in-play | tier A reads as a quality ranking but is the WORST 5-day tier (TECH_WATCH −2.05% vs A −3.45%, SOFT_A −4.01%) | state the measured fade expectation in the artifact and stop the tier names reading as quality |
| #92a/#92b preopen | the 09:50 tape's `pct`/`price` is a FROZEN 09:30 print, and the two slots are not nested | publish the anchor age on the tape and say which slot a name came from |
| #16 options flow | the book publishes names with unusual FLOW, not a direction, but reads as a watchlist | put the bias tag in the headline |
| #09 sweep | `m2_10d_move_pct` is published EMPTY (the screen's E/F branches never fill it) — a blank column reads as a value | fill it at the source, or drop it from the CSV contract (it is a published-column change, so it needs a marker bump) |
| #09 sweep | the short/long books carry MIXED VINTAGES in one file (`source`/`data_as_of` differ row to row) | publish the per-row signal date next to the folder date |
| #07 focus-rvol | the NEAR MISS tier (+1.73%, 60.5% up) beats ALERT (−1.40%) | publish the near-miss tier as its own book; stop presenting ALERT as the best tier |
| #09 sweep | the SHORT book is the strongest signal measured (+3.28% vs SPY at T+5, 71.5% winners, t=+7.86) and is still filed under the momentum books | promote it to a first-class short screen with a documented entry and a stop |
