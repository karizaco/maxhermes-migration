# IMPROVEMENTS — 2026-12-18: cron #04 — the STOP travels with its variants, and the 5-day-low window is read off ONE series (contract v6 → v7)

- **Date:** 2026-12-18
- **Scope:** cron #04 (`reversal-bullish-3:55`) and cron #04b (`reversal-bullish-settled`) —
  `tools/reversal_bullish.py` (the screen), `tools/check_bonde_artifact.py` (the gate),
  `tools/test_bonde_stop_rule.py` + the new `tools/test_bonde_v7_fields.py` (the contract tests),
  the skill spec and the two deployed prompts.
- **Status:** fixed in run-time-fetched files ⇒ the next fire picks it up; the two prompt files are
  re-deployed separately (byte-exact) so the published gate list stays honest.

---

## 1. The stop now travels with its variants

Until now the artifact published ONE stop: Bonde's body low, capped at 2.5% from the entry, with a
`stop_class` of `STRUCTURAL` / `BODY_LOW` / `CAPPED` / `NO_LEGAL_STOP`. That made the 2.5% cap
**unmeasurable**: every number ever scored on this screen was scored with Bonde's capped stop, so
"should the cap be 3.5%?" could only ever be argued, never tested.

v7 publishes the variants beside the headline stop on every row:

| field | meaning |
|---|---|
| `stop` | **THE stop** — Bonde's rule with the 2.5% max-loss cap (unchanged; this is what is traded) |
| `stop_uncapped` | his default level with NO cap: the body low, or the bar low when the body low sits on the entry |
| `stop_cap35` | the same level under a **3.5%** cap |

**A cap TIGHTENS a stop.** The capped level is the CLOSER of the two prices:
`stop_cap35 = MAX(stop_uncapped, entry * 0.965)`. (The first implementation used MIN, i.e. it
published a stop further from the entry than the cap allows — the new unit test caught it in the
first run.)

The checker re-derives both from the published fields — `stop_uncapped` must equal the published
body low (or the bar low when the body low is degenerate) and `stop_cap35` must equal
`MAX(stop_uncapped, entry * 0.965)` — so a variant that contradicts its row is rejected. The
contract test fault-injects exactly that (`stop_uncapped` that contradicts the body low →
REJECTED).

**What this buys:** the next rebuild can score **all three stops on the same book** without
re-pulling the screen. The 2026-12-02 audit could only compare stop rules by re-running the whole
screen (and that experiment, scaling the stop to each name's own volatility, made returns WORSE:
T+5 +0.29% → −0.68%).

---

## 2. The 5-day-low window is ONE series, and the seam is asserted

**The defect.** The 5-day-low gate compares TODAY's low (the TradingView scanner) with the prior
four sessions' lows (shibui's settled history, with a Nasdaq fallback per ticker). That is a
**cross-provider comparison**: two series, two consolidation conventions, two adjustment regimes.
Two measured consequences:

- The published `low_5_prev` column is the prior **five** sessions' minimum while the gate uses the
  prior **four** — two numbers describing different windows on the same row (the 2026-12-01 audit
  found this and never fixed it, because renaming a published column changes the CSV contract).
- A corporate action inside the window breaks the comparison. Measured on 2026-12-07: the published
  candidate **IP** (DS Smith spin-off distribution) clears the washout gate on the engine's history
  and FAILS it on an independently fetched raw series — the ex-distribution reference price is
  ≈29.64, so the raw five-session history never shows the decline the gate is looking for. The
  2026-12-01 audit's polygon series shares the defect (grouped_daily is split-adjusted, not
  distribution-adjusted).

**The fix, in two parts.**

1. **One series when the provider has it.** The history is now fetched *including* the signal
   session (the same query, one extra row — no extra bridge calls), so when the provider carries
   its own bar for the session, the signal bar and the window come off **the same series**
   (`f1_window_source = provider_same_series`). This is the settled slot and every replay.
2. **An asserted seam when it does not.** In the live slot (before the close) no history provider
   has the session's bar yet, so the seam is asserted instead: the scanner's implied prior close
   must agree with the history series' prior close within **max(0.02, 0.4%)**, and a name that
   disagrees is **not published** (`f1_window_source = live_bar_seam_asserted`).

**The tolerance is measured, not guessed** (2026-12-17, 786 names of the universe compared
session-for-session against an independent settled series):

| comparison | agree | disagree |
|---|---|---|
| the scanner's close vs an independent settled close (same session) | **783 / 786 = 99.62%** | 3 (MWH −3.49%, PCAR −1.78%, HBAN −1.19%) |
| the scanner's implied prior close vs the prior session's settled close | **784 / 786 = 99.75%** | 2 (MWH +6.91%, HBAN +1.71%) |

The exceptions are corporate actions and stale prints — **exactly** the cases where a mixed-series
5-day low is meaningless. So the assertion withholds ~0.25–0.4% of names, and those are the ones
that were previously judged on two different series.

**Published per row:** `low_4_prev` (the window the gate uses), `low_5_prev` (the five-session
minimum) and `f1_window_source`. The checker asserts `low_4_prev >= low_5_prev` (the five-session
minimum can only be at or below the four-session window) and that `f1_window_source` is one of the
two closed values; both are fault-injected.

---

## 3. What did NOT change

- **The headline stop.** `stop` is still Bonde's rule with the 2.5% cap; the variants are
  reference-only. Nothing about what gets traded changes.
- **Every gate.** The v6 gate set (green body, volume conviction, ADR ≥ 2%, ≤ 2 consecutive down
  closes, and the rest) is untouched, as is the ranking (volume conviction, then DCR).
- **The volume-conviction floor** — re-tested on 2026-12-17 and it stays at 100%.

---

## 4. The contract moved v6 → v7

- `tools/reversal_bullish.py` and `tools/check_bonde_artifact.py` carry `bonde-artifact-v7`; the
  checker FAILS CLOSED on a superseded marker (v3/v4/v5/**v6**).
- The checker requires and re-derives the new fields: `stop_uncapped`, `stop_cap35`, `low_4_prev`,
  `f1_window_source` (both in the CSV and, for the stops, in the Candidates table).
- `tools/test_bonde_stop_rule.py` moves to a v7 fixture and fault-injects the new gate AND the new
  fields (46 checks). The new `tools/test_bonde_v7_fields.py` tests the ENGINE side: the four stop
  cases, the window fields and the seam rule (16 checks).
- The skill spec carries the new criterion rows (5-day low, stop variants), the CSV column
  contract, the checker's membership list and the fetch ladders now grep
  `bonde-artifact-v[567]`.
- The engine keeps a literal `bonde-artifact-v5` string in a comment so the **deployed** prompt's
  ladder still resolves the engine until the prompts are re-pointed; both prompt files now grep
  `bonde-artifact-v[567]`.

---

## 5. The open measurement this unlocks

Now that every row carries all three stops, the next rebuild can score the **same candidate set**
under three risk rules — Bonde's 2.5% cap, the uncapped structural stop, and a 3.5% cap — and
answer the cap question with a number instead of an opinion. The 2026-12-02 audit's one experiment
on this (scaling the stop to each name's own ADR) is the cautionary precedent: wider stops cut
stop-outs (64.5% → 42.4%) and still made returns worse (T+5 +0.29% → −0.68%). **A tighter cap may
be the edge, and the artifact now carries the data to check it.**