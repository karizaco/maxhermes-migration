# IMPROVEMENTS — 2026-12-17: cron #04 — the VOLUME floor survives its re-test, and ONE gate is added (contract v5 → v6)

- **Date:** 2026-12-17
- **Scope:** cron #04 (`reversal-bullish-3:55`) and cron #04b (`reversal-bullish-settled`) —
  `tools/reversal_bullish.py` (the screen), `tools/check_bonde_artifact.py` (the gate),
  `tools/test_bonde_stop_rule.py` (the contract test), the skill spec and the two deployed prompts.
- **Status:** fixed in run-time-fetched files ⇒ **no `cron_update` needed for the engine**; the two
  prompt files are re-deployed separately (byte-exact) so the published gate list stays honest.

---

## 1. What was measured

The **volume-conviction floor** (added 2026-12-02) was re-tested exactly the way the ADR floor was
tested on 2026-12-02, and a **new gate** was tested against the same rebuilt book.

**Method (the audit method, `docs/GATE-AUDIT-cron04-november-2026.md`):**

- The screen is **rebuilt from settled bars** for every session and the routine's **own gate code**
  (`tools/reversal_bullish.py`) is applied to it — not a re-implementation of the gates.
- Window: **65 sessions, 2026-09-16 → 2026-12-16**, 874 names per session.
- Universe: the TradingView scan (`mcap > $5B`, NYSE/NASDAQ/AMEX, `type=stock`, `close >= $5`,
  `average_volume_10d_calc > 1M`), with market cap as of today — the same look-ahead the
  2026-12-01 audit accepted and documented.
- Entry at the **settled close** of the signal day. **TRADEABLE**: Bonde's own stop rule — the stop
  goes in the next morning at the published level, and if the low breaks it inside the horizon the
  trade ends AT THE STOP (a trade that closes up but was stopped on the way is a loss).
- T+1 / T+5 means with a 10,000-draw bootstrap 95% CI.

**Two data caveats that bound the result (state them whenever these numbers are quoted):**

1. **The bars are Nasdaq's consolidated daily history, not polygon's `grouped_daily`** the audit
   used, so the volume denominators differ from the shibui series the live engine reads. The
   comparison between variants is internally consistent (one source for every variant), but the
   absolute levels are not the audit's.
2. **The raw close series breaks the washout leg around corporate actions.** On 2026-12-07 the
   published candidate **IP** (DS Smith spin-off distribution) passes the washout gate on the
   engine's shibui history and fails it on raw Nasdaq closes: the ex-distribution reference price
   is ≈29.64, so the raw five-session history never shows the decline the gate is looking for.
   The audit's polygon series shares this defect (grouped_daily is split-adjusted, not
   distribution-adjusted). **IP is the one published passer the rebuild misses.**

**Validation of the rebuild** (the audit validated against the published list before trusting its
own numbers). Restricted to the sessions published under the CURRENT contract:

| session | published | rebuild |
|---|---|---|
| 2026-12-02 | — | — |
| 2026-12-04 | APA | APA |
| 2026-12-10 | CAG, GIS, LTH | CAG, GIS, LTH |
| 2026-12-14 / 12-15 | — | — |
| 2026-12-01 | BURL (published under v4) | **HRL** — exactly what the v5 gate set returns |

5 of 12 exact, 4 of 7 published passers shared. The rebuild **adds** 16 names the live 15:40 read
rejected — the known partial-bar effect (a settled bar carries ~10% more volume than a 15:40 read)
plus the universe look-ahead (CRL, which is inside today's $5B/1M-volume universe but was not on
2026-12-08) — and **misses** IP and OMC. Both misses are explained above / by the live-vs-settled
bar difference, not by a gate bug.

---

## 2. The VOLUME floor: re-tested, and it SURVIVES — no change

| variant (65 sessions) | n (tradeable) | T+1 | T+5 | T+5 95% CI | T+5 up% | stop T+1 |
|---|---:|---:|---:|---|---:|---:|
| **current gate set (vol ≥ 100%)** | 72 | +0.51% | **+0.92%** | **[+0.07, +1.88]** | 19.4% | 55.3% |
| vol ≥ 80% | 96 | +0.42% | +0.72% | [+0.04, +1.49] | 18.8% | 53.9% |
| vol ≥ 150% | 18 | +0.06% | +0.17% | [-0.95, +1.72] | 11.1% | 66.7% |
| NO volume floor | 134 | +0.46% | +0.53% | [-0.02, +1.13] | 16.4% | 55.9% |
| **failed ONLY the volume floor** | 62 | +0.42% | **+0.07%** | [-0.49, +0.76] | 12.9% | 56.5% |

The near-miss bucket is the decisive line: names that cleared every other gate and failed only the
volume floor average **+0.07% at T+5 against +0.92% for the passers**. Dropping the floor costs 39
points of T+5 mean and pushes the CI back across zero; tightening it to 150% concentrates the book
on capitulation names that then fade (+0.17%, 66.7% stopped on day 1). With the floor the book is
positive in October (+0.98%), November (+1.27%) and December (+0.40%) **separately** — the same
robustness standard the 2026-12-02 audit applied to the volume lever.

**What changed my mind:** a single week (2026-12-07 → 12-11) in which the volume-only cohort's
next session averaged **+0.96%** (n=12) suggested the floor was costing the best runners. Over
65 sessions the same cohort averages +0.07%. **A one-week sample is not a gate test**, and the floor
stays exactly where it is.

---

## 3. The new gate: at most 2 consecutive down closes into the signal bar

Three down closes in a row is a **slide**, not an exhaustion: the reversal bar has to turn AFTER a
washout, not inside one. `drop_days` (the run of consecutive down closes ending on the signal bar)
was already a published column; v6 makes it a membership rule.

| cohort (65 sessions, tradeable) | n | T+1 | T+5 | T+5 95% CI | T+5 up% | stop T+1 |
|---|---:|---:|---:|---|---:|---:|
| **kept (≤ 2 down closes)** | 49 | +0.79% | **+1.22%** | **[+0.10, +2.52]** | 22.4% | **49.0%** |
| removed (3+ down closes) | 23 | -0.06% | +0.27% | [-0.71, +1.52] | 13.0% | 68.0% |
| the whole current book (reference) | 72 | +0.51% | +0.92% | [+0.07, +1.88] | 19.4% | 55.3% |

It lifts the book from +0.92% to **+1.22%** at T+5, cuts day-1 stop-outs from 55.3% to **49.0%**,
and is positive in October (+1.28%, n=28) and November (+2.14%, n=11) separately. The removed cohort
is a worse, more stop-prone book (+0.27%, 68% stopped on day 1).

**What it changes on the December book:** on 2026-12-10 **GIS (3 down closes) and LTH (4) leave the
candidate set and CAG (2) stays**; on 2026-12-16 G, HOOD and LMT leave. The rule is visible in the
artifact — `drop_days` is on every candidate row and the gate matrix carries a
"9. ≤2 down closes" column.

---

## 4. What did NOT change (and why)

- **The long-term-trend gate stays.** Re-tested at the same time: dropping it gives +0.78% at T+5
  (CI [-0.08, +1.78]) against +1.22% with it, and pushes day-1 stop-outs from 49.0% to 64.0%. Same
  conclusion as 2026-12-02.
- **The ADR floor stays at 2%.** Put back to 3% on top of the new gate it gives +1.43% on 32 trades
  with a CI of [-0.05, +3.29] — indistinguishable from noise, and it shrinks the book.
- **The tight body-low stop stays.** Unchanged from 2026-12-02.
- **The ranking stays** `vol_vs_30d_avg_pct` descending, then DCR.

---

## 5. The contract moved v5 → v6

- `tools/reversal_bullish.py` and `tools/check_bonde_artifact.py` carry `bonde-artifact-v6`; the
  checker FAILS CLOSED on a superseded marker (v3/v4/**v5**).
- The checker asserts the new gate on every published row: `drop_days <= 2`.
- `tools/test_bonde_stop_rule.py` is updated to a v6 fixture and **fault-injects** the new gate:
  a candidate with 3 consecutive down closes must be REJECTED, and one below the volume-conviction
  floor must be REJECTED, while a compliant v6 artifact must PASS.
- The skill spec carries the new criterion, the re-test tables and the new CSV column requirement.
- The engine keeps a literal `bonde-artifact-v5` string in a comment so the **deployed** prompt's
  fetch ladder — which greps for v5 — still resolves the new engine until the prompt is re-pointed
  at v6. The prompt files now grep `bonde-artifact-v[56]`.

---

## 6. What this changes for the next fire

The gate set is now: 5-day low, DCR ≥ 0.60, shadow > body, hammer (≥ 2×), small body (≤ 0.30),
green body, decline + washout, ADR ≥ 2%, close ≥ $5, long-term trend, **≤ 2 consecutive down
closes**, volume ≥ 290k, volume ≥ 100% of the 30-session mean, minv3, avg vol 30d — ranked by volume
conviction then DCR. The first fire under v6 is the next 15:40 ET slot.