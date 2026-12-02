# IMPROVEMENTS — 2026-12-02: cron #04 — the gate set was MIS-WEIGHTED, and the fix is three measured changes

- **Date:** 2026-12-02
- **Scope:** cron #04 (`reversal-bullish-3:55`) — `tools/reversal_bullish.py` (the screen),
  `tools/check_bonde_artifact.py` (the gate), the skill spec and the deployed prompt.
- **Evidence base:** a 53-session audit (2026-09-16 → 2026-11-30, 43,067 name-days) that
  REBUILT the screen from settled bars, entered at the settled close, and scored it on
  Bonde's OWN stop rule. Full method and tables: `docs/GATE-AUDIT-cron04-november-2026.md`.
- **Status:** fixed in run-time-fetched files ⇒ **no `cron_update`, no redeploy**. The deployed
  prompt's marker strings moved v4 → v5 in the repo, so the next fire fetches the new engine
  and the new gate.

---

## 1. What the audit found

The screen had **no measurable edge**. Over 53 sessions the published gate set returned a 5-day
mean of **+0.18%** with a bootstrap 95% CI of **[-0.24, +0.67]** — indistinguishable from zero —
and **87.5%** of the trades were closed by the stop. The November run that produced the
published output was no better: traded with the published stops, the 56 published passer-events
returned **+0.31% at T+1 (18 winners of 56)** and **−0.53% at T+5 (2 winners of 45)**, in a month
when SPY fell 2.55%.

Two gates were actively costing more than they screened, and one was missing entirely:

| missed gate (candle gates passed, this one history gate failed) | n | T+1 | T+5 | T+5 up% | stop hit T+1 |
|---|---:|---:|---:|---:|---:|
| f1 5-day low | 46 | +0.36% | +0.06% | 8.7% | 71.7% |
| f5 decline/washout | 119 | +0.47% | +0.56% | 18.7% | 66.4% |
| **f6 ADR ≥ 3%** | 87 | +0.26% | **+0.68%** | **26.5%** | **44.8%** |
| f8 trend | 197 | +0.41% | +0.42% | 9.8% | 75.0% |
| ALL PASSERS | 155 | +0.54% | +0.18% | 11.1% | 61.3% |

## 2. The three changes

### 2.1 ADR floor softened 3% → 2%

`G["adr_min"]` 0.03 → 0.02. The names that failed the 3% floor beat the passers and were
stopped out far less often. Dropping the gate outright scored +0.37% at T+5 (CI [0.00, +0.78])
against the old set's +0.18%; a 2% floor keeps a slow-mover screen while admitting the names
that worked.

### 2.2 VOLUME CONVICTION gate added, and the candidates RANKED by it

New gate `f_volume_conviction`: the session must trade at least its own 30-session average
volume (`volume >= 1.0 * avg_vol_30d`). The RANKING changed from *DCR then ADR* to
**`vol_vs_30d_avg_pct` descending, then DCR** — the routine used to order names on candle
geometry alone, and the measured edge was carried by the reversals with volume behind them.

| variant (53 sessions, tradeable) | n | T+1 | T+5 | T+5 95% CI |
|---|---:|---:|---:|---|
| V0 old gate set | 155 | +0.54% | +0.18% | [-0.24, +0.67] |
| V7 drop f6 (ADR) | 242 | +0.44% | +0.37% | [0.00, +0.78] |
| V17 drop f8, top 3/day by volume | 127 | +0.69% | +0.70% | [+0.02, +1.51] |
| V11 drop f8, vol ≥ 100% | 181 | +0.62% | +0.63% | [+0.03, +1.32] |
| V10 drop f8, vol ≥ 150% | 63 | +0.69% | +1.18% | [-0.08, +2.69] |

The volume lever was positive in October and November SEPARATELY — the only lever that was.

### 2.3 GREEN BODY required

New gate `f3d_green_body`: `close >= open`. The published shadow test `(o-l) > (c-o)` is
**trivially true for a red bar** (the right-hand side is negative), so the gate set never
tested the bar's DIRECTION: a down bar with a long lower shadow is not the reversal this
screen hunts. The artifact now publishes `body_dir` (`GREEN`/`RED`) on every row.

## 3. What was deliberately NOT changed

- **The long-term-trend gate (criterion 8) stays.** Relaxing it admits names whose AVERAGE
  return looks better (+0.42% vs +0.18%), but **75% of them are stopped out on day 1** (vs 61%
  for the passers) and only 9.8% finish a 5-day hold in profit. The average is carried by the
  survivors, not by the trade. This is the one relaxation that would have promoted a name the
  audit did not support.
- **The tight body-low stop stays.** Scaling the degeneracy threshold to each stock's own
  volatility (0.5 × ADR20) moves 85 of 110 rows to a wider stop, cuts stop-outs (64.5% → 42.4%
  at T+1) and makes returns WORSE (T+5 +0.29% → −0.68%). The tight stop is cutting losers
  early at a small price.

## 4. Two defects found on the way (not fixed here)

1. **`low_5_prev` is one session wider than the gate that uses the 5-day low.** The gate
   compares today's low with the prior FOUR settled sessions (a five-session window), while
   the published `low_5_prev` column is the prior FIVE sessions' minimum. On 2026-12-01 BURL
   published `low_5_prev = 231.76` (23 Nov) next to a 5-day-low ✓ at 234.10 — two numbers
   describing different windows, on the same row. The gate is right; the column is the odd one
   out. **Not changed** — renaming a published column changes the CSV contract.
2. **The computed TL;DR caveat can mis-describe a Day-2 reaction bar.** It reads "No
   capitulation: … the flush lacked conviction" — true of TODAY's bar, misleading about the
   setup when the flush was the PRIOR session (30 Nov printed 143% of the 30-session mean).
   **Not changed** — the caveat is computed from the data by design.

## 5. A method finding that still stands

**A 15:55 read understates volume.** The closing auction adds roughly 10% of the day's shares
AFTER the read: across 51 published rows the live read sat at 90.9% of the 30-session mean
while the closed session was 100.3% (MKSI 52% → 101%, DLTR 47% → 96%). One row published as
LOW_VOLUME (LW, 19 Nov) was CAPITULATION at the close. The new volume gate is therefore judged
on the LIVE volume, which is **stricter** than the settled test the backtest used — the
artifact says so, and a name sitting just under 100% live may well have cleared it at the
close.

## 6. The contract moved v4 → v5, and the checker now ENFORCES the new rules

Both `tools/reversal_bullish.py` and `tools/check_bonde_artifact.py` carry the marker
`bonde-artifact-v5`; the fetch ladders in the skill spec and the deployed prompt grep for it.
The checker FAILS CLOSED on a superseded marker (a v3/v4 artifact was produced under a
different gate set, so it cannot contain the new rules' membership) and asserts, on every
published row, that the candidate satisfies the gates that decide membership: green body
(`close >= open`, and `body_dir == GREEN`), ADR ≥ 2%, `vol_vs_30d_avg_pct` ≥ 100, DCR ≥ 0.60,
body ratio ≤ 0.30. Fault injection confirms each assertion bites (a red body, a 90% volume row
an ADR of 1.5% and the published v4 artifact all fail the gate).

## 7. What this changes for the next fire

The gate set is now: 5-day low, DCR ≥ 0.60, shadow > body, hammer (≥ 2×), small body (≤ 0.30),
**green body**, decline + washout, **ADR ≥ 2%**, close ≥ $5, long-term trend, volume ≥ 290k,
**volume ≥ 100% of the 30-session mean**, minv3, avg vol 30d — ranked by volume conviction
then DCR. The first fire under v5 is 2026-12-02 15:55 ET.

For reference: on the 2026-12-01 session the v5 set returns **HRL** (Hormel), which the OLD
set excluded on the 3% ADR floor (its ADR is 2.55%). The v4 run published BURL for that
session, and BURL no longer qualifies — its bar closed RED and its volume was 90% of the
30-session mean. The published 2026-12-01 artifact is left untouched: it was a live 15:55
read under the rules in force at the time.
