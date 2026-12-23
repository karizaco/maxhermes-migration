# Cron #12 — cross-asset-correlation-snapshot: improvements

## 2026-11-04 — `correlation_matrix.py` does not emit `series.json` / `mats_partial.json`

The skill spec's render command references three data files:

```
--current  /workspace/data_cross/mats.json
--partial  /workspace/data_cross/mats_partial.json
--series   /workspace/data_cross/series.json
```

`correlation_matrix.py` writes **only `mats.json`**. It fetches the full Yahoo series
(`yahoo_series`), aligns them (`common_dates`) and clips them to the window, but it never
persists them — and it computes the partial-session matrix nowhere. Both extra files are
therefore missing on every run, and `correlation_report.py` silently omits the
**Performance** table, the **price-level appendix** and the **Effect of the excluded partial
session** section (it tolerates the missing args).

**Why this matters:** the partial-session section is the artifact's proof that excluding the
in-progress bar changed no conclusion, and the performance table is the only place the reader
sees the window's returns. Both are load-bearing, and both were absent by default.

**Fix used on 2026-11-04 (this run):** a thin wrapper (`build_series.py`) that **imports**
`correlation_matrix` and reuses its own `yahoo_series` / `common_dates` / `build_sql` /
`shibui_sql` functions to produce both files — so the series alignment and the partial matrix
stay on the helper's code path, and the partial matrix is still computed **server-side**
(DuckDB `corr()` via the MCP bridge), never by hand.

**Recommendation:** make the helper emit these two files itself, so the spec's render command
works verbatim and no wrapper is needed:

- `series.json` — `{symbol: [[date, adjclose, rawclose], ...]}`, spanning from ~2 weeks
  **before** the window start (the matrix's first return observation needs the prior close as
  its base) through **today** (the intraday column needs the partial bar). The renderer reads
  `series[s]` as a list of 3-tuples and ignores the third element.
- `mats_partial.json` — `{"matrix_returns": {...}}` for the same window **including** the
  in-progress session, computed with `build_sql` + `shibui_sql` over the extended date set.

Watch-outs found on this run:

- `series.json` must include the session **before** the window start, otherwise the
  performance table's 6-month return is one bar short of the matrix it describes.
- The intraday column must come from the snapshot's **own** series, not a live quote feed —
  the renderer's `as_of` guard drops stale quotes, and the snapshot's own partial bar is
  already dated correctly.
- The sandbox clock reports `America/New_York` as **EST (UTC-5)** on 2026-11-04, i.e. one hour
  behind the true Eastern wall clock (DST ended 2026-11-01). The platform's scheduler fires on
  the same clock, so the fire instant and `derived_at_et` are mutually consistent — but do not
  use the sandbox ET stamp to infer real market-clock time.

## 2026-11-05 — the three fixes landed

### 1. The helper emits `series.json` and `mats_partial.json` itself

`correlation_matrix.py` now writes **all three** files the renderer reads, so the spec's
render command works verbatim with no wrapper:

| File | Written by | Contents |
|---|---|---|
| `mats.json` | the helper | the published server-side returns matrix, the matched-length prior-week matrix, source health |
| `series.json` | the helper | `{symbol: [[date, adjclose, rawclose], …]}`, from `SERIES_LEAD_DAYS = 14` days before the window start through today |
| `mats_partial.json` | the helper | `{"matrix_returns": {…}}` for the same window **including** the in-progress session, via the helper's own `build_sql` + `shibui_sql` — server-side DuckDB `corr()`, never by hand |

`yahoo_series()` now returns **two** series (`basis_close`, `raw_close`) so the third slot
of each `series.json` row carries the raw close while the second carries the basis close
the matrix was computed from.

### 2. The renderer FAILS when a required input is missing

`--series` and `--partial` are now **required**, and a missing/unreadable/shapeless file
aborts with exit 3 and a message naming the file. Until this they were optional, and
because the helper did not write them, a missing file silently dropped `📈 Performance`,
`🧪 Effect of the excluded partial session` and `📎 Appendix — price-level correlations`
while the run reported success.

Two honesty guards came with it:

- `partial_includes_in_progress` is published in the front matter. When the in-progress
  session was **not** available for every proxy, the partial matrix equals the published
  one and every delta is 0.0000 — the section now says that outright instead of claiming
  "no conclusion changes".
- When there is no prior-week matrix, the front matter reads `regime_shift: unknown`, not
  a silent `no`.

### 3. The duplicate-window assertion, and the reply that leads with the implication

New `tools/check_cross_asset_artifact.py` is the routine's **permanent pre-push
assertion** — it absorbs the one-off task `verify-cron12-window-roll-2026-11-05`
(`window_end_derived_from_data`, `n_sessions`, colour bands) and adds the
**duplicate-window** refusal: if `cross-asset/` already holds a file whose window end
equals the derived one, the run does not publish a second artifact for that window.

The reply's first `### Signal` line is now the artifact's `signal_line`, computed by the
renderer from the same numbers the tables use:

```
SPY–TLT +0.31 → bonds move WITH equities, so TLT is a weak diversifier, not a hedge against a growth selloff; best equity offset in the universe is UUP–SPY -0.34 · best diversifier QQQ–TLT +0.16 · largest pair move 0.0346 vs the 0.20 regime-shift threshold (0.1654 to go)
```

Three facts, in order: the **hedge implication**, the **best diversifier**, and the
**distance to the shift threshold**.

`tools/test_cross_asset_contract.py` proves the contract is satisfiable AND that the
checker bites: it renders a conforming artifact from synthetic data, requires the checker
to accept it, then mutates it nine ways (stale derived flag, stale contract marker,
dropped section, missing colour band, ragged table, missing signal line, a partial
section overstating its proof, a reply without the implication, a reply without the
threshold) plus a duplicate window, and requires the checker to fail each one. It also
proves the renderer refuses a missing `--series` / `--partial` and an omitted `--series`.

**Nothing was deployed with `cron_update`.** The contract lives in the SKILL spec and in
the two scripts, all fetched at RUN time, so the next fire picks it up with no prompt
edit and therefore no drift risk. The deployed #12 prompt is untouched.

### Fetch hardening (a stale copy must never win)

The SKILL's script fetch now demands a **capability marker** in each file:
`correlation-matrix-v2` in the helper, `cross-asset-v4` in the renderer. The contents API
is tried first (authoritative, not CDN-cached), then jsDelivr, then raw — and the old
single-URL `curl` with no marker check is gone. An older helper does not write the two
files at all, and an older renderer drops three sections instead of failing; either one
must be recognised and rejected rather than used.

## 2026-12-17 — the daily artifact is ~50% yesterday's file, and the 6-month window is the wrong instrument for a daily routine

**Why this review happened.** User request, 2026-12-17: *"analyze how the routine run outputs differ day over day (last 15-20 days)… if the output is very similar every day, focus more on the trend change… if the routine says every day that GLD is negatively correlated to UUP that is a bit useless."*

**Method.** All 23 published artifacts, 2026-11-13 → 2026-12-16, were parsed (front matter, the 8×8 matrix, the TL;DR, the whole file) and the matrices were independently recomputed from Yahoo 1y daily bars. **Validation:** the recomputed 127-session matrix at window end 2026-12-15 matches the published artifact to a **max absolute difference of 0.0049** across all 28 pairs, so the measurements below describe the artifact that is actually published.

### Finding 1 — the output barely changes, and half of it is literally yesterday's file

| Measure (23 artifacts, 22 day-over-day transitions) | Value |
|---|---|
| Artifact lines byte-identical to the previous day's file | **40–64%** (mean ~50%) |
| Published matrix movement, mean abs Δ per pair per day | **0.0083** (median 0.0040, p90 0.0226) |
| Pairs moving more than 0.02 in a day | **12%** |
| Pairs whose magnitude band (`🟥🟧🟨🟩🟦`) ever changed in 23 days | **7 of 28** |
| Pairs effectively frozen (total range ≤ 0.05 across 23 days) | **8 of 28** |
| Days the headline `regime_shift: no` flag would have fired | **0 of 23** (max pair move 0.0336–0.1352 vs a 0.20 threshold) |

The frozen eight are exactly the "obvious" ones: SPY–QQQ (+0.93 → +0.94), QQQ–EEM, SPY–IWM, SPY–^VIX, IWM–EEM, QQQ–^VIX, QQQ–IWM, SPY–EEM. **The artifact's most prominent field has carried zero information for a month.**

### Finding 2 — the TL;DR varies in wording but repeats in content

Consecutive-day TL;DR similarity averages 0.27, so the prose *looks* fresh. The repeated-sentence scan shows it is not: *"the risk-off plumbing is intact: SPY–^VIX -0.9x"* (3 days), *"GLD–UUP -0.45 shows gold still leaning against the dollar"* (2 days), *"no regime shift — the largest week-over-week pair move is 0.0x"* (3 days). The one machine-derived line, `signal_line`, has carried the clause *"bonds are effectively uncorrelated with equities…"* on **17 consecutive days**.

### Finding 3 — what DID move is clean, and it is exactly two dimensions

Every pair that drifted ≥ 0.10 across the 23 days involves **TLT (7 pairs) or UUP (6 pairs)** — none other:

| TLT pairs | UUP pairs |
|---|---|
| SPY–TLT +0.24 → -0.02 · IWM–TLT +0.42 → +0.15 · QQQ–TLT +0.11 → -0.09 | SPY–UUP -0.28 → -0.14 · UUP–EEM -0.23 → -0.07 · UUP–^VIX +0.28 → +0.16 |
| TLT–EEM +0.18 → -0.03 · TLT–GLD +0.26 → +0.10 · TLT–^VIX -0.16 → +0.03 | QQQ–UUP -0.18 → -0.04 · IWM–UUP -0.31 → -0.18 · GLD–UUP -0.56 → -0.46 |
| TLT–UUP -0.33 → -0.22 | |

The month was about **bonds and the dollar**; the equity block, gold and vol were static. That is a publishable story — and it is buried under 28 rows of matrix and a TL;DR that re-states the static facts.

### Finding 4 — the 6-month window is a LAGGING ECHO that has been contradicting the recent regime

Recomputing the same matrix over **20 sessions** instead of 127:

| Day-over-day movement of the matrix | 127 sessions (published) | 20 sessions |
|---|---|---|
| mean abs Δ per pair | 0.0083 | **0.0326** (3.9×) |
| median abs Δ | 0.0040 | **0.0137** (3.4×) |
| p90 abs Δ | 0.0226 | **0.0782** (3.5×) |
| pairs moving > 0.02 | 12% | **43%** |
| max abs Δ | 0.0722 | 0.4492 (6.2×) |

The published matrix is not noise — it moves in the **same direction** as the 20-session truth on **70%** of day-over-day moves — it is a *smoothed echo* that lags by weeks. The consequence is a material error in the artifact's headline:

- On **13 of the last 20 window ends** the published hedge verdict **disagreed** with the 20-session truth, and on **10 of the last 12**.
- Latest: published **SPY–TLT -0.02** says *"bonds neither hedge nor amplify a growth selloff"*; the last 20 sessions say **-0.44** — bonds *are* a hedge right now.
- **18 of 28 pairs** sit in a different magnitude band between the two views; 9 of 28 differ by more than 0.25.

So the routine can be perfectly computed and still be materially wrong about the current regime. That is the finding that matters most.

### Finding 5 — the small-cap rotation question, answered with a number

The request offered *"IWM getting stronger versus QQQ"* as an EXAMPLE of the trend-change framing that was wanted — not as a hypothesis of the reviewer's. Measured, for the record: alignment gap (mean correlation to SPY/EEM/GLD, IWM minus QQQ) is **-0.077 → -0.070** over 13 days at 6 months; **-0.047 → -0.050** at 20 sessions. Flat in both views. **There is no small-cap-vs-growth rotation signal in the correlation structure right now** — and because a flat separation is a result, the artifact should say so explicitly rather than leave the reader to infer it from a static matrix.

The small-cap story that *is* real: **IWM–TLT +0.15 at 6 months vs -0.38 at 20 sessions** — small caps have unlinked from rates in the recent tape.

### Finding 6 — dispersion: the trend the matrix hides

Average |corr| to the other seven proxies, 20-session window, last six sessions: **TLT 0.25 → 0.38** (rising — bonds are re-entering the complex; invisible in the current artifact), UUP 0.12–0.16 (lowest), QQQ/SPY/EEM 0.71–0.73, IWM 0.64–0.67, GLD 0.43–0.54.

## Recommendations

Ordered by value per unit of work. **R1–R4 are the core; R5–R7 are formatting and cadence.**

**R1 — Publish a regime matrix (20 sessions) next to the structural one (127 sessions).**
The headline becomes the 20-session matrix; the 127-session matrix stays as the structural anchor. Implementation: one extra `corr()` pass inside the helper's own DuckDB SQL over the last 20 common sessions (same aligned date set, so the VIX-session trap cannot recur), and a second matrix block plus a *"structural vs regime"* comparison table in the renderer. No extra Yahoo calls — the series are already fetched.

**R2 — Make a CHANGE LEDGER the headline, with a MEASURED threshold.**
Publish per-pair movement since the previous snapshot. The raw 20-session matrix is jumpy, so use a **3-day median** of the daily readings: measured daily movement distribution becomes median **0.0061** (from 0.0188), p90 **0.0644**, p95 0.1111. Recommend flagging a pair when its smoothed 20-session correlation moves **≥ 0.06** (the measured p90) and publishing that distribution in the artifact.
**Do not reuse the 0.20 regime-shift threshold** — it was calibrated on the 6-month matrix, and a threshold never ports across a metric change. Measured behaviour at 0.06: **0–15 pairs flagged per day, median 1** — most days would legitimately read *"no material change"*, which is the honest answer and never appears in the current product.

**R3 — Derive the TL;DR from the ledger instead of writing it by hand.**
The renderer already computes `signal_line` from the same numbers the tables use; extend it to lead with **what moved** (top 3 moved pairs, direction, magnitude) and keep the level facts to one line. Hand-written prose is what let the artifact re-state `GLD–UUP` for three weeks while `SPY–TLT` walked from +0.24 to -0.02.

**R4 — Add a one-line "known and unchanged" block.**
Name the stable pairs and their last movement (SPY–QQQ, SPY–^VIX, GLD–UUP, the equity block) with their last change, so the reader is told once what does *not* need a daily read — directly answering the complaint that "GLD is negatively correlated to UUP" every day is useless.

**R5 — Publish a dispersion / leadership section.**
Each proxy's average |corr| to the other seven (20-session) plus the IWM-vs-QQQ alignment gap, **published even when flat** — *"no small-cap rotation signal"* is a result.

**R6 — Cut the duplication.** The 8×8 matrix, the 28-pair flat heatmap and the Highlights section overlap; the heatmap is the largest block and the most redundant. Drop it from the daily artifact (keep it in a weekly full edition).

**R7 — Resolve the cadence/product mismatch.** The skill is titled a *weekly* correlation matrix while the cron fires Mon–Fri, producing five publishes a week of a weekly product. Either a weekly full publish plus daily change-ledgers, or keep the daily cadence and make the change-ledger the product. Recommend: **daily ledger + weekly full matrix**.

**R8 — Extend the contract.** Bump the marker to `cross-asset-v5`, extend `tools/check_cross_asset_artifact.py` to assert the regime matrix, the change ledger and the known-unchanged block are present, that the published threshold is the measured one (and is not 0.20), and that the TL;DR is derived rather than hand-written; keep all 24 current assertions; extend `tools/test_cross_asset_contract.py` with mutations proving the new clauses bite. **No `cron_update` is needed** — the procedure lives in the run-time-fetched SKILL and scripts, so the next fire picks it up.

**Not changed by this review:** no script, no prompt, no schedule, no published artifact was modified. This section is the evidence for the changes above; implementing them is a separate, explicit decision.

## 2026-12-17 — R1 to R6 IMPLEMENTED: the artifact now leads with what CHANGED

**Scope:** cron #12 (`cross-asset-correlation-snapshot`), files `correlation_matrix.py`,
`correlation_report.py`, `tools/check_cross_asset_artifact.py`,
`tools/test_cross_asset_contract.py` and the skill spec. **No `cron_update` was needed** —
the procedure is fetched at run time, so the next fire picks it up.

### What changed

| # | Change | Where |
|---|---|---|
| R1 | The **regime view**: five consecutive 20-session matrices (the same server-side DuckDB `corr()`), computed in ONE extra bridge call and written to `mats_regime.json` | `correlation_matrix.py` |
| R2 | The **change ledger** becomes the headline: the day-over-day movement of the 3-day-median-smoothed 20-session correlation, with severity per pair, and a MEASURED threshold | `correlation_report.py` |
| R3 | The **TL;DR is derived** from the ledger, never hand-written | `correlation_report.py` |
| R4 | A **Known & unchanged** block names the pairs that did not move, once | `correlation_report.py` |
| R5 | A **Dispersion & rotation** section: each proxy's mean \|corr\| to the other seven (regime vs structural) plus a cross-sectional separation table | `correlation_report.py` |
| R6 | The flat 28-pair heatmap ships in the **FULL EDITION only** (the first fire of an ISO week) | `correlation_report.py` |

### The threshold is measured, and it is NOT 0.20

The ledger threshold is **0.07** — the measured 90th percentile of the smoothed 20-session
daily movement, computed with the implementation's own definition (20-session windows,
19 in-window returns, 3-day median smoothing): **p50 0.0082, p90 0.0727, p95 0.1142, p99
0.2319 over 6,412 pair-day observations** (2025-12-17..2026-12-16).

The structural 0.20 shift threshold is **not** reused: it was calibrated on the 6-month
matrix, and a threshold never ports across a metric change. The checker now REFUSES a
ledger carrying 0.20, and refuses one outside [0.04, 0.10].

At 0.07 the median day flags 1 pair and 39% of days flag none — which is the point:
"nothing material moved" becomes a publishable answer instead of a silent repeat of
yesterday's levels.

### Validation (all measured, not claimed)

- **The contract test is green**: the contract is satisfiable AND every breach is caught —
  12 NEW mutations (dropped ledger, dropped known-and-unchanged, the structural threshold
  ported onto the ledger, an uncalibrated threshold, a missing ledger max move, the wrong
  regime window, a lying `full_edition` flag, a hand-written TL;DR, a TL;DR that disagrees
  with its own ledger, a dispersion table missing a proxy, a reply missing the ledger's
  largest move, a reply missing the ledger threshold) plus the 9 pre-existing ones and the
  duplicate-window case.
- **The renderer refuses a missing `--regime-matrices`** (exit 3) — the same fail-loudly
  rule `--series` and `--partial` already had.
- **The server-side regime matrix matches an independent local recomputation to 0.000001**
  (max abs difference over all 28 pairs, window 2026-11-18 -> 2026-12-16).
- **A real dry run passes 28/28 checker assertions** (live Yahoo series, server-side
  matrices, 5 regime windows, lean edition).
- The dry run's TL;DR reads, in full: *"Nothing material moved — no pair cleared the 0.07
  threshold … **Current regime (20 sessions): SPY-TLT -0.48 - bonds offset equity risk, so
  TLT still hedges a growth selloff** … **Structural anchor (6 months): SPY-TLT -0.03 —
  bonds are effectively uncorrelated with equities**"*. That single paragraph is the case
  for R1: the old artifact would have said only the second half, for weeks.

### Operational notes

- The helper now makes **5 bridge calls** per fire (structural, prior-week, regime-triple,
  partial, cross-check) instead of 4. The bridge is metered per CALL, and the five regime
  windows come back in ONE call, not five.
- The full edition is derived mechanically (the run date's ISO week differs from the window
  end's), so no schedule logic is needed anywhere.
- The `mats_regime.json` windows are anchored on the PUBLISHED window end, so the
  in-progress session is never inside a regime window.

**Not changed:** the deployed cron #12 prompt, the schedule, the universe (8 proxies), the
6-month structural window, the 0.20 structural threshold, and every published artifact.
---

## 2026-12-23 — Yahoo's 2026-12-22 daily bar was NULL on every host and range; the window silently cannot roll

**Fire:** 2026-12-23 10:00 ET → artifact `cross-asset/2026-12-23.md` (window ending **2026-12-22**).
**Found by:** the cron #12 fire itself. The duplicate-window gate would have caught the symptom;
this is the cause.

### What happened

Yahoo's Chart API returned a **fully NULL daily bar for 2026-12-22** — every field
(`close`, `adjclose`, `open`, `high`, `low`, `volume`) — for **all eight proxies**, on
**both** hosts (`query1`, `query2`) and at **every** range (`5d`, `10d`, `1mo`, `3mo`, `1y`).
The helper's own fetch log showed `nulls: 1` per symbol.

**The session was NOT a holiday.** Three independent facts say it traded:

| Evidence | Value |
|---|---|
| Bridge `market-recap get_quotes` `previous_close` (live 2026-12-23) | SPY 728.70, QQQ 669.19, IWM 265.58, TLT 79.88, GLD 329.68, UUP 29.68, EEM 56.69, ^VIX 17.35 |
| `shibui.stock_quotes` rows for 2026-12-22 | identical closes for all seven ETFs |
| CBOE official `daily_prices/VIX_History.csv` | `12/22/2026` close = `17.350000` |

### Why it nearly published a duplicate

`yahoo_series()` drops null bars, so 2026-12-22 left the **common date set**. The derived
window end stayed at **2026-12-21** — exactly the window the **2026-12-22** artifact already
published (129 sessions → 128, return obs 128 → 127). Without intervention the run would have
shipped a byte-duplicate of yesterday's artifact, and the **duplicate-window assertion** would
(exactly as designed) have refused it at the gate.

Note the trap's shape: **the artifact looks fine.** Nothing in the output says "a session is
missing" — the window simply does not roll, and the reader sees yesterday's numbers again.

### The repair, and why the recovered close is EXACT

The 2026-12-22 close was recovered with **two independent confirmations each** (shibui + the
bridge's live `previous_close` for the ETFs; CBOE's official VIX history + the bridge for
`^VIX`).

The published matrix is on an **`adjclose`** basis, so "is the raw close the adjusted close?"
had to be answered, not assumed. It is: for **all eight** proxies Yahoo's `adjclose` equals its
raw close at **both** 2026-12-21 and 2026-12-23, so the adjustment factor is **1.0** across
2026-12-21 → 2026-12-23 — **no ex-dividend intervened**, and the recovered raw close IS the
2026-12-22 `adjclose`, exactly rather than approximately.

### How it was applied

**The fetched helper was NOT edited.** `correlation_matrix.py` (marker `correlation-matrix-v3`)
was run unmodified; its single data entry point `yahoo_series()` was wrapped in a separate
wrapper (`/workspace/repair_run.py`) that injects the one bar per symbol before the helper's own
code path continues. This is the **same pattern** the 2026-11-04 section of this document
already uses for `series.json` / `mats_partial.json` — import the helper, reuse its functions,
never fork its logic.

Everything load-bearing stayed intact:

- the matrix is still computed **server-side** by shibui's DuckDB `corr()` over the injected
  values (never by hand in the agent);
- the window end is still **derived from the data** (`--window-end auto`) — now **2026-12-22**,
  129 sessions, 128 return observations;
- every table is still generated by `correlation_report.py`; no table was hand-written;
- **shibui's independent cross-check** (computed from shibui's own table, not the Yahoo series)
  independently spans 2026-06-23 → **2026-12-22** with 128 return observations — it never carried
  the Yahoo hole, so it independently confirms the repaired window end;
- the contract gate passed **36/36**, including `no duplicate window (checked 41 published
  artifact(s); window 2026-12-22 is new)`.

### What a future fire should do

1. **Never treat "the window did not roll" as "there was no new session."** Check first whether
   the last completed session is missing from the *source* or genuinely absent from the
   *calendar*. The bridge's `previous_close` is the cheapest disambiguator: if it differs from
   the last bar in the series, the session happened and the data has a hole.
2. **A null bar is a SOURCE defect, not a `no data` result.** It must appear in
   `## Source health` (the artifact's deviations section documents it) — it is not a rate limit
   and it is not a holiday.
3. **The recovery needs two confirmations per symbol**, and the basis question (raw vs adjusted)
   must be answered from the series itself, not assumed.
4. **A cheaper, fully server-side alternative exists for this routine:** shibui's own
   `stock_quotes` table carried 2026-12-22 for all seven ETFs the whole time. The published
   matrix could have been computed from shibui alone, with Yahoo as the cross-check rather than
   the primary. Worth considering for the next revision of the skill spec.

**Not changed:** the deployed cron #12 prompt, the schedule, the universe (8 proxies), the
6-month structural window, the 0.20 structural threshold, the 0.07 ledger threshold, and every
previously published artifact.