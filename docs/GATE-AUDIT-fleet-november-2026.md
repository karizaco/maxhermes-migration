# GATE AUDIT — the rest of the fleet: what each screen actually picked, and what it returned

- **Date:** 2026-12-02
- **Scope:** every routine that publishes a NAME book — cron #06, #07, #08, #09, #15/#15b, #16,
  #17, #92a/#92b (cron #04 was audited separately: `docs/GATE-AUDIT-cron04-november-2026.md`).
- **Evidence base:** the published November artifacts of each routine, read straight from
  `karizaco/minimax-cloud-outputs` at `origin/main`, scored against a market-wide OHLCV panel
  (polygon `grouped_daily`, the same series `_shared/rvol_fetch.py` uses) for the whole US market
  from 2026-08-17 to 2026-12-01.
- **Status:** **measurement only — no routine was changed.** Every proposal below needs an
  operator decision.

---

## 1. Method, and why the entry price is the whole argument

Each screen is entered at **the price the routine itself makes tradeable**:

| routine | fires | entry used here |
|---|---|---|
| #08 pre-market-gapper | 08:30 ET | that session's OPEN (the gap is known pre-open) |
| #92a preopen tape | 08:30 ET | that session's OPEN |
| #15 earnings reactions | 08:15 ET | that session's OPEN (US rows) |
| #07 focus-rvol | 09:45 ET | that session's CLOSE (intraday signal) |
| #17 in-play (open) | 09:50 ET | that session's CLOSE |
| #17 in-play (preclose) | 15:50 ET | the NEXT session's OPEN |
| #09 daily sweep / short / long books | 18:30 ET | the NEXT session's OPEN |
| #16 options flow | 16:35 ET | the NEXT session's OPEN |

Returns are close-to-close at T+1 and T+5 sessions after the entry session, and each window is
compared with **SPY over the identical window** (IWM as a second benchmark, because several of
these books are small-cap heavy). November 2026 was a DOWN market: **SPY −2.55%, QQQ −3.37%,
IWM −1.98%** from 11-02 to 11-30, so the absolute numbers need the relative ones.

## 2. Master scoreboard

| product | n name-events | dates | T+1 mean | T+1 vs SPY | beat% | T+5 mean | T+5 vs SPY | beat% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| #09 tier-A (18:30) | 81 | 17 | +0.74% | **+1.00%** | 53.8% | −1.14% | +0.27% | 54.4% |
| #09 focus (18:30) | 204 | 17 | −0.09% | +0.47% | 51.6% | −2.05% | −0.25% | 53.5% |
| #09 master (18:30) | 17,440 | 17 | −0.47% | +0.09% | 50.1% | −2.54% | −0.10% | 53.9% |
| #07 focus-rvol (09:45) | 1,770 | 18 | +0.27% | +0.12% | 50.7% | **+0.66%** | **+0.53%** | 54.6% |
| #08 gapper (08:30) | 240 | 20 | −0.09% | +0.42% | 52.9% | −1.84% | −0.26% | 55.2% |
| #09 short book | 186 | 18 | −1.52% (long side) | −0.81% | 50.0% | −6.08% | −3.28% | 40.6% |
| #09 long book | 306 | 18 | +0.61% | +0.38% | 54.8% | **+1.46%** | **+1.99%** | 55.6% |
| #17 in-play (09:50) | 10,562 | 17 | +0.40% | +0.24% | 50.7% | −1.15% | −1.04% | 45.6% |
| #17 in-play (15:50) | 24,813 | 20 | −0.18% | +0.11% | 51.1% | −2.64% | −1.38% | 44.7% |
| #92a preopen (08:30) | 4,989 | 18 | −1.32% | −0.35% | 47.5% | −3.40% | −3.07% | 42.9% |
| #92b preopen (09:50) | 4,269 | 18 | −0.70% | −0.34% | 46.0% | −2.37% | −2.56% | 43.9% |
| #15 reactions | 3,067 | 18 | −0.59% | −0.15% | 49.8% | −1.39% | −0.58% | 48.9% |
| #16 options flow | 141 | 18 | −0.30% | −0.04% | 53.0% | −4.28% | −2.79% | 45.6% |

**The short book, scored with the sign it is meant to trade** (a short candidate wants a
FALL): **T+5 +6.08% mean, +3.28% vs SPY, 71.5% winners, t = +7.86** over 165 events with 5-day
data. It is the strongest signal measured anywhere in this fleet.

## 3. Per-routine verdicts

### 3.1 #09 short book — STRONG, and for a reason nobody wrote down

Scored as a short: T+5 **+6.08%** (median +3.81%), 71.5% winners, t=+7.86; T+1 +1.52%, 57.8%.
The screen selects `qullamaggie_5d_gainers` — names up ≥25% over five sessions, ≥$50M ADV,
ADR ≥ 5%, within 25% of the SMA200 — and the published rows are **not forward-filtered**: the
rows arrive with the parabolic move already in them and the FIRST reversal day already in the
price (FRMI +35.9% over five sessions, then −16.3% on the publication day; SLS +113%, then
−17.2%). So the book is effectively a **reversal detector, not a momentum book** — and that is
why it works. Two structural defects to fix: the files carry **mixed vintages** (the folder date
is not the signal date — `source` and `data_as_of` differ row to row), and `m2_10d_move_pct` is
**structurally empty** (the pipeline writes a NULL the E/F branches never fill — blank ≠ 0).

### 3.2 #07 focus-rvol — the only big book with a positive 5-day, and its tiers are backwards

T+5 **+0.66%** mean, **+0.53% vs SPY**, 56.1% winners, t=+1.72 (1,169 events). But by its OWN
tiers: **NEAR MISS +1.73% (60.5% up, t=+3.93, 803 events) > WATCH −1.70% > ALERT −1.40%** (132
events). The routine ranks the most extreme volume the other way round from its results.

The thresholds are `RVOL_REQUIRED_BUCKET = 1.5`, `NEAR_MISS_FLOOR = 1.275` (= 1.5 × 0.85),
and the alert rule is a **crossing** — `rvol_now ≥ 1.5` AND `prev_session_rvol < 1.5` — on a
time-of-day-normalised metric (the same clock window against the prior ten sessions, which is
the right way to do it). Its own `rvol_trend` signal is mildly better ACCELERATING at T+5 (+0.82%
vs +0.57% DECELERATING), but DECELERATING is better at T+1 (+0.67% vs −0.04%). Neither tier
ordering is monotonic — the ALERT tier is small and noisy and should not be read as the best.

### 3.3 #09 tier-A / focus / master — the tiering works, and the BOOK ITSELF splits in two

Tier-A beats focus beats master at T+1 (+1.00% / +0.47% / +0.09% vs SPY) and at T+5 on the
MEDIAN (+1.37% / +0.44% / −1.62% absolute; 52.6% / 51.4% / 38.1% up). So the tighter subsets DO
concentrate — but tier-A publishes ~5 names a day, and its T+5 MEAN is −1.14% because a handful
of names blow through.

**The sharper finding: splitting each book by the ORIGIN of the name splits it into a winner and
a loser — and the winner is the setup cohort, not the book.**

| book | cohort | n | T+1 vs SPY | beat% | T+5 vs SPY | beat% | screen-session move (median) |
|---|---|---:|---:|---:|---:|---:|---:|
| master | setup+momentum | 2,444 | **+3.54%** | **69.2%** | **+3.25%** | **65.2%** | +0.00% |
| master | momentum only | 1,687 | −1.09% | 40.4% | **−3.28%** | **36.1%** | **+6.10%** |
| focus | setup+momentum | 112 | +1.42% | 59.8% | +0.09% | 52.3% | +10.30% |
| focus | momentum only | 81 | −1.97% | 43.2% | +0.64% | 52.4% | +9.87% |
| tier-A | setup+momentum | 45 | +1.28% | 62.2% | +1.54% | 58.3% | +12.73% |
| tier-A | momentum only | 33 | −1.45% | 48.5% | +1.77% | 54.5% | +9.62% |

The discriminator is the book's own `chg_pct_resolved` — **how much the name had already moved
on the screen session**. In tier-A the median name had already risen **+12.07%** (84% of the book
up, 66 of 81 up more than 4%). The names that had NOT already spiked are the ones that worked;
the ones that had are the ones that gave it back. The same signal appears independently in the
book's own setup flags: the 6 tier-A rows carrying one (wicky breakout / ATR shrink / MA
shrink) are +2.68% at T+5 (66.7% up) against −0.43% (49.1% up) for the 55 unflagged rows.

**Freshness is the other lever in this book**: names carried from an older session are −6.79% at
T+5 against −2.06% for fresh ones (master), and −8.42% vs −0.59% (tier-A). A carried name should
either be dropped or explicitly flagged as stale.

### 3.4 #17 in-play — a MOVER board, and the movers fade

24,813 name-events at 15:50: T+1 −0.18% (+0.11% vs SPY) but T+5 **−2.64%** (−1.38% vs SPY,
44.7% beat). By tier at 15:50: **TECH_WATCH −2.05% beats tier A −3.45% and SOFT_A −4.01%** —
the board's own best tier is its worst 5-day performer, which is what "in play" means when the
names are movers. The 09:50 book is the same story with a milder slope (T+5 −1.15%). SOFT_A at
15:50 loses 4.08% overnight in 75% of cases. **This board is fine as "what is moving" and wrong
as a directional book**; if it is traded, the evidence says fade it, not follow it.

### 3.5 #92 preopen tape — the confidence rating is ANTI-predictive

T+5 **−3.40%** (08:30) and **−2.37%** (09:50) — the mover-book fade again. The interesting part
is the routine's own confidence field: **high confidence −11.90% (17.1% winners), medium
−13.24% (30.2%), low −2.01% (45.6%), unverified +4.69% (75%)**. The buckets are small (82 and 43
events) and the sample is one falling month, so this is a flag, not a verdict — but a "dated,
checkable catalyst" in a down tape is more often a name that is deteriorating for a stated
reason than a name about to turn. Two structural notes: the 09:50 tape's `pct`/`price` is a
**frozen 09:30 print** (the tradeable 09:50 price is not on the tape), and the two slots are NOT
nested (only ~126 of ~250 tickers are shared between 08:30 and 09:50).

### 3.6 #15 earnings reactions — flat at best, and the table mixes three price bases

US-tradeable rows only: T+5 **−0.78%** (−0.18% vs SPY, 51.6% beat) — i.e. **no edge, no harm**.
The foreign rows read −4.25% but are not US-tradeable at the US open: the EU/UK rows are
**mid-session live snapshots** at 08:00 ET and ASX is already closed, so one forward-return
column mixes a live bar, a settled bar and a pre-open base. Two fixes: split the foreign rows
out of the US-returnable set, and rename the `Chg %` column — **it is yesterday's move**, not
today's; the live signal is `Pre-mkt %`. Anyone reading `Chg %` as the signal double-counts a
return that already happened.

### 3.7 #08 pre-market-gapper — thin, and the tape-only tier is the worst

T+1 −0.09% (+0.42% vs SPY), T+5 −1.84% (−0.26% vs SPY). The book screens the PRIOR sweep's
12-name Focus roster for gaps: flag gate = |gap| ≥ 4% AND pm_volume ≥ 50,000 AND exec_shares ≥
25, with a six-value verdict vocabulary (FLAGGED / BORDERLINE_THIN / BORDERLINE_TAPE_ONLY /
BORDERLINE_INTRADAY / NO_PRINT / BELOW). By verdict: **BORDERLINE_INTRADAY is the best tier**
(T+1 +1.32%, +1.70% vs SPY, 63.3% beat) and **BORDERLINE_TAPE_ONLY is the worst** (T+5 −10.16%,
22.2% up, n=9 — a name seen only on the executed tape).

Three structural findings from the artifacts themselves:
- **The gap threshold is not the gate.** On 2026-11-25, 7 of 12 names had |gap| ≥ 4% and were
  still published as BORDERLINE_THIN — SMTC −6.18% on **one** executed share, APLD −4.75% on
  five. The `flag_reason` field pre-empts the trade; a naive gap filter would admit rounding
  artifacts.
- **The denominator is contested and material.** 11 of 12 rows on 2026-11-25 carry a
  `CONFLICT:` note; recomputing the gap against the rejected source moves it by up to
  **+5.61pp** (APLD −4.75% → +0.87%, NVDA −5.27% → −3.13%).
- **The routine's own headline metric is not a hold.** It reports the gap-to-CLOSE move from the
  reference close ("pre-market gainers ≥4% had a median day change of +5.08%, 80.8% closed
  green"), i.e. the day the move landed — not what a buyer at the open made. That is why the
  book reads well and the forward returns do not: 80.8% of the gaps closed green *from the
  prior close*, but entering at the open is a different trade.

The book also overlaps #07 (on 2026-11-25 the gapper book is #07's focus roster 12/12; ALAB is
FLAGGED in #08 and ALERT in #07 the same day), so the two books are not independent samples.

### 3.8 #16 options flow — a flow-ranking, not a directional book

141 name-events, T+5 −4.28% (−2.79% vs SPY). The call side and the put side both fell, so the
composite (a z-score blend of peer ratio, expiry share, option % of cash and V/OI) ranks
*unusual flow*, not direction. The book publishes a bias tag and a universe note; it should not
be read as a long/short list, and the universe (top 60 by cash volume plus 8 routine names) makes
it a large-cap book whose 5-day mean is mostly market.

## 4. Three cross-cutting findings

1. **Every "state detector" book fades; every "setup" book held — and the same split runs
   right through the #09 books themselves.** The books that select names for HAVING MOVED — #17
   in-play, #92 preopen, #08 gapper — are negative at 5 days on the long side. The books that
   select a SETUP — #07 focus-rvol, the #09 long book — are the positive ones. Inside the #09
   master book the same split is worth **+3.25% vs SPY at T+5 for the setup cohort against
   −3.28% for the momentum-only cohort (65.2% vs 36.1% beat rates, t=+7.33 vs −18.77)**. The
   single predictor is how far the name had already moved on the screen session. The fleet's
   screens are mostly state detectors, and a 5-day hold on a state-detected mover is a fade bet.
   That is not a defect in the screens; it is a defect in READING them.
2. **Three books rank their own tiers backwards** (tier A under TECH_WATCH at 15:50; ALERT under
   NEAR MISS at 09:45; BORDERLINE over BELOW at 08:30). In each case the top tier is the most
   extreme, and extremity is not what paid.
3. **Signal dates and vintages are not always the publication date.** The short/long books mix
   `t1` and `fresh+t1` rows in one file; the earnings book's `Chg %` is yesterday's move; the
   09:50 preopen tape carries a frozen 09:30 print. A study keyed on the folder date silently
   measures the wrong bar.

## 5. Proposals (NOT implemented — each needs an operator decision)

| # | routine | proposal | evidence |
|---|---|---|---|
| 1 | #09 short book | promote it to a first-class SHORT screen with a documented entry (next open) and a stop; it is the strongest signal in the fleet | +3.28% vs SPY at T+5, 71.5% winners, t=+7.86 |
| 2 | #07 focus-rvol | publish NEAR MISS as its own book and stop presenting ALERT as the best tier | NEAR MISS +1.73% / 60.5% vs ALERT −1.40% |
| 3 | #09 tier-A | drop or explicitly flag names carried more than one session | carried −6.79% vs fresh −2.06% (master) |
| 4 | #17 in-play | state the fade in the artifact ("expect the 5-day give-back") and stop tier A reading as a quality ranking | T+5 −2.64%; TECH_WATCH beats tier A |
| 5 | #92 preopen | measure the confidence field in the routine's own scorecard; investigate why high confidence is anti-predictive | high −11.90% vs low −2.01% |
| 6 | #15 reactions | split foreign rows out of the US-returnable set; rename `Chg %` to "prior session %" | foreign −4.25% vs US −0.78% |
| 7 | #08 gapper | demote BORDERLINE_TAPE_ONLY; it is the worst tier | −10.16% at T+5, n=9 |
| 8 | #16 options flow | publish the bias tag as the headline, or stop publishing the names as a watchlist | both sides −4.28% |
| 9 | #08 gapper | publish the gap CONFLICT count per book; 11 of 12 rows on 11-25 carried one | gaps move up to +5.61pp |
| 10 | #09 tier-A / focus / master | **split each book by origin class** — publish the setup cohort as its own tier and label the momentum cohort as a fade watchlist | master book: setup +3.25% vs SPY at T+5 (65.2% beat, t=+7.33) vs momentum-only −3.28% (36.1% beat, t=−18.77) |
| 11 | #09 book family | publish `chg_pct_resolved` (the screen-session move) on every row — it is the single best predictor of whether the name still has move left | tier-A median name had already risen +12.07%; 66 of 81 rows up more than 4% |

## 6. Caveats that matter

- **One month, one regime.** November fell. Every conclusion here is "relative to SPY over the
  same window"; none of them is a claim about a bull market.
- **Small samples where it matters.** The short book (165), the long book (250), tier-A (57 at
  T+5), the preopen confidence buckets (82 and 43) and the gapper verdicts (9-105) are small. The
  t-statistics are printed; treat t<2 as a flag.
- **The universe is reconstructed** from the TradingView scan with each name's share count implied
  from today's market cap. Names that changed float materially, or were delisted, are out.
- **Forward data ends 2026-12-01**, so the last five sessions' books have truncated 5-day windows
  (that is why n falls at T+5).
- **Books overlap.** The long-reversal names are largely already in the 09:45 focus book (AAOI,
  IONQ, MSTR, IREN, JOBY, SMMT, BTDR), so the fleet's books are not independent samples.
- **No costs, no slippage, no borrow cost** on the short book.
- The 5-day/1-day windows are close-to-close. The #04 audit additionally scored the TRADEABLE
  outcome (stop first); the same treatment would tighten several of these conclusions.
