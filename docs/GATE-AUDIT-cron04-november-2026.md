# Bonde reversal-bullish (cron #04) — gate audit, November 2026

Analysis date: 2026-12-01. **No gate, definition, script or prompt was changed.** This is a
measurement document; every proposal below still needs an operator decision.

## What was measured

- The routine's own gate code (`tools/reversal_bullish.py`) applied to every session.
- Bars: polygon `grouped_daily` OHLCV for the whole US market, 2026-08-25 -> 2026-11-30
  (the same consolidated series `_shared/rvol_fetch.py` uses; verified to reproduce the
  stocktwits denominator to 0.000075%).
- Universe: the TradingView scan (mcap > $5B, NYSE/NASDAQ/AMEX, type=stock, close >= $5,
  avg vol(10d) > 1M) with market cap as of each date reconstructed from today's cap and
  implied share count.
- Forward returns: entry at the SETTLED close of the signal day. Two metrics:
  - close-to-close (+1d, +5d)
  - TRADEABLE: Bonde's rule — the stop goes in the next morning at the published level; if the
    low breaks it inside the horizon the trade ends at the stop. A trade that closes up but
    was stopped on the way is a LOSS.
- Validation: the rebuild reproduces the published passer list EXACTLY on 6 consecutive runs
  (2026-11-17 -> 11-25) and shares 49 of 63 published passer-events across November. The
  divergences are all explainable: the 11-02 run used the older canonical-T+1 method, the
  live 15:55 print differs from the settled bar (CCL, EQX, MKSI, DLTR, PATH), and seven
  names (ARXS, FUTU, IT, EAT, OC, ICLR, KRMN) are no longer in today's universe.

## Headline (final: 53 sessions, 2026-09-16 -> 2026-11-30)

Market backdrop over the same window: **SPY -2.80%, QQQ -6.61%, IWM -3.63%.**

The current gate set has no measurable edge. Tradeable T+5 mean **+0.18%**, bootstrap 95% CI
**[-0.24, +0.67]** (spans zero), 87.5% of trades closed by the stop, and only **11.1%** of
5-day trades finish in profit. The best-supported changes are:

| variant (53 sessions) | n | T+1 mean | T+5 mean | T+5 95% CI | T+5 up% | stop T+5 |
|---|---|---|---|---|---|---|
| V0 CURRENT (all 13 gates) | 155 | +0.54% | +0.18% | [-0.24, +0.67] | 11.1% | 87.5% |
| V7 drop f6 (ADR >= 3%) | 242 | +0.44% | +0.37% | [0.00, +0.78] | 16.7% | 82.4% |
| V26 drop f5 (washout) | 274 | +0.51% | +0.34% | [-0.03, +0.76] | 14.3% | 84.9% |
| V28 drop f8+f5+f6 | 1063 | +0.36% | +0.31% | [+0.12, +0.50] | 17.0% | 82.6% |
| V11 drop f8 + vol >= 100% | 181 | +0.62% | +0.63% | [+0.03, +1.32] | 11.3% | 89.3% |
| V17 drop f8, top 3/day by volume | 127 | +0.69% | +0.70% | [+0.02, +1.51] | 13.7% | 86.3% |
| V10 drop f8 + vol >= 150% | 63 | +0.69% | +1.18% | [-0.08, +2.69] | 12.1% | 87.9% |
| V15 drop f8, top 1/day by shadow ratio | 47 | +0.78% | +0.51% | [-0.48, +1.68] | 11.6% | 86.0% |

Near-miss buckets (candle gates passed, exactly ONE history gate missed), tradeable, 53 sessions:

| missed gate | n | T+1 mean | T+5 mean | T+5 up% | stop hit T+1 |
|---|---|---|---|---|---|
| f1 5-day low | 46 | +0.36% | +0.06% | 8.7% | 71.7% |
| f5 decline/washout | 119 | +0.47% | +0.56% | 18.7% | 66.4% |
| **f6 ADR >= 3%** | 87 | +0.26% | **+0.68%** | **26.5%** | **44.8%** |
| f8 trend | 197 | +0.41% | +0.42% | 9.8% | 75.0% |
| ALL PASSERS | 155 | +0.54% | +0.18% | 11.1% | 61.3% |

## Headline

November was a DOWN market (SPY -2.55%, QQQ -3.37% from 11-02 to 11-30). The screen's
published output, traded with Bonde's own stop rule, did not beat that tape:

| published November set (n=56) | T+1 tradeable | T+5 tradeable |
|---|---|---|
| mean | +0.31% | **-0.53%** |
| median | -0.16% | -0.53% |
| winners | 18/56 (32%) | **2/45 (4%)** |
| stop hit | 68% | 84% |

Only two published names finished a 5-day hold in profit: IRM (11-06, +6.8%) and TMUS
(11-19, +4.7%). Every other 5-day trade was closed by the stop.

## The gates, ranked by what they cost

Earlier cut, 34 sessions (2026-10-13 -> 2026-11-30), tradeable T+5, bootstrap 95% CI:

| variant | n | T+5 mean | 95% CI |
|---|---|---|---|
| V0 CURRENT (all 13 gates) | 99 | +0.29% | [-0.25, +0.91] |
| V7 DROP f6 (ADR >= 3%) | 153 | +0.55% | [+0.08, +1.08] |
| V17 DROP f8, top 3/day by volume | 72 | +1.27% | [+0.24, +2.49] |
| V10 DROP f8, require volume >= 150% | 39 | +2.02% | [+0.27, +4.20] |
| V14 drop f6+f8, green body, volume >= 100% | 70 | +0.94% | [-0.14, +2.19] |

Near-miss buckets (candle gates passed, exactly ONE history gate missed), tradeable:

| missed gate | n | T+1 mean | T+5 mean | T+5 up% | stop hit T+1 |
|---|---|---|---|---|---|
| f1 5-day low | 30 | +0.61% | +0.43% | 13.3% | 66.7% |
| f5 decline/washout | 84 | +0.47% | -0.11% | 9.7% | 69.0% |
| **f6 ADR >= 3%** | 58 | +0.27% | **+1.02%** | **27.8%** | **48.3%** |
| f8 trend | 123 | +0.72% | +0.89% | 11.0% | 74.6% |
| ALL PASSERS | 110 | +0.30% | +0.29% | 13.1% | 64.5% |

Read-outs:
- **f6 (ADR >= 3%) is the clearest offender.** Names that fail it do BETTER, with fewer
  stop-outs. Dropping it is the only single change whose CI excludes zero on both windows.
- **f8 (trend) is the user's hypothesis, and it is half right.** Relaxing it admits names
  with better average returns, but 74.6% of them are stopped out on day 1 (vs 64.5% for the
  passers) — the average is carried by the survivors, not by the trade. On its own it does
  not pay; it only pays combined with a volume filter (V10/V17).
- **f1 (5-day low) and f5 (washout) are earning their place.** Dropping f1 made T+5 worse
  (-3.93% close-to-close in November); f5 near-misses have the worst 5-day up-rate (9.7%).
- **Volume conviction is the missing ingredient.** The published set was overwhelmingly
  LOW_VOLUME. Requiring >= 100-150% of the 30-session mean is the strongest single lever,
  and ranking the day's candidates by volume is the most consistent one (positive in both
  October and November, both horizons).
- **A green body (close >= open) is worth adding.** The published shadow test `(o-l) > (c-o)`
  is trivially satisfied by a RED body, so the current gate set does not test direction at all.
- **The tight stop is NOT the problem.** Scaling the body-low degeneracy threshold to the
  stock's own volatility (0.5 x ADR20) moves 85 of 110 rows to a wider stop; the stop-hit
  rate falls (64.5% -> 42.4% at T+1) but returns get WORSE (T+5 +0.29% -> -0.68%). The tight
  stop is cutting losers early at a small price. Keep it.

## A method defect the backtest exposed: the 15:55 volume read

The live bar's volume at 15:55 is not the session's volume. Across 51 published November rows
the live read understated the closed-session volume by **9.4 points on average** (median 0.9),
with the worst gaps on heavy auction names (MKSI 51.9% -> 101.4%, DLTR 47.0% -> 95.7%,
NXT 44.9% -> 69.4%). One row published as LOW_VOLUME (LW, 11-19) was CAPITULATION at the
close (148.5% -> 151.6%).

Today it is the difference between the two candidate names: the published artifact says BURL
traded **60%** of its 30-session average (871,844 shares at 15:55); the settled session was
**1,304,923 = 90%** (and the artifact's headline "No capitulation" bullet understates it by
30 points). EBAY's settled volume was 6.20M = **140.6%** of its mean.

## The live-vs-settled bar

The published runs used the 15:55 print; the backtest uses the settled close. Where the two
differ materially the gate outcome flips (CCL DCR 0.532 settled vs pass at 15:55; EQX 0.536;
MKSI hammer; DLTR washout). A routine that publishes a gate verdict from a pre-auction print
is publishing a verdict that the closing print can overturn.
