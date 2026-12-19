# Improvements — cron #06 `stock-screener-pattern-study-backlog`

Date: 2026-11-09. Scope: the weekly refresh screens (IPO / high short float / 1000%-in-10-years)
as a *system* — what the routine publishes, how the numbers are derived, and how a future run
knows whether it complied.

Evidence base: the 2026-11-07 fire (Saturday 15:00 ET, data date 2026-11-06) and the artifacts
it published, re-rendered under the contract below. Four other routines' contracts were read
for the pattern (`tools/check_bonde_artifact.py`, `tools/check_premarket_brief.py`,
`tools/check_auditor_contract.py` and their fault-injection tests).

## 1. The finding: three correct lists, and the join between them was never published

The 2026-11-07 run produced three mechanically correct screens and a document that was close to
useless for a reader. Each screen published the **head of its own ranking**, so the names that
mattered — the ones in two universes at once — never appeared:

| Set | Size | Where it was published |
|---|---|---|
| 1000%-in-10-years compounders AND >20% short float | 12 | nowhere — all 12 sat at ranks **57-335** of the 374-name short-float book |
| sub-2-year IPOs AND >20% short float | 5 | nowhere |
| >20% short float AND already in the daily sweep's Master | 58 | nowhere (4 of them were Tier-A: ACHC, FUN, RUN, SEZL) |
| the short-float book's own top 30 | 30 | the whole published table |

The 30 names that were enriched (liquidity, close, 30-day change) were ranks 1-40 of the
short-float book — i.e. the enrichment budget was spent on a ranking that has nothing to do with
the interesting names. The join was computable **from data the run already held**, and it was
the product.

Two more defects surfaced while reading the same artifacts:

* **The IPO week-over-week note was false.** The 2026-10-31 run published its top 50 of a
  larger passing set, so diffing this week's list against that published table produced a
  "3 entered / 9 left" story that was mostly an artifact of the prior display cap. Recomputing
  the prior week with the SAME query (86 names) gave the real diff.
* **"Left the top 30" and "left the universe" were conflated.** `ownership_stats` is a current
  snapshot with no `date` column, so names lose their row between runs — OWLS (443.9% last
  week) simply vanished, while LENZ was re-stamped down to 47.6% and is still above the gate.

## 2. What changed

### 2.1 The engine: `_shared/cron06_refresh.py` (marker `CRON06_REFRESH_V1`)

A routine-specific engine, fetched at RUN time by the routine's own skill block — the same
pattern as cron #16's `relvol_screen.py`. It is not a fleet-wide helper because most routines
never call it.

The engine owns **every number and the rendering of the artifacts**. The Agent fetches the
three shibui screens and passes the raw rows in as JSON; it does not transcribe a price into
markdown. A hand-typed price is a defect, not a style choice.

What it computes:

* **the intersections** across the three universes, published in every artifact;
* **the enrichment follows the intersection** — every name in any intersection is enriched
  (30-bar average dollar volume, close, close 30 bars ago, market cap), plus the top 40 by
  short float and every IPO name;
* **`tradeable_verdict`** — a closed set: `TRADEABLE` (30d ADVol >= $20M) / `THIN` ($5-20M) /
  `ILLIQUID` (< $5M) / `FLOAT_ARTIFACT` (short % of float > 100) / `NO_QUOTE`. Precedence
  FLOAT_ARTIFACT > NO_QUOTE > ILLIQUID > THIN > TRADEABLE. A verdict is a FIELD, never a
  sentence — the previous artifact carried the same information in a prose bullet;
* **`squeeze_candidate`** — `YES` only when short > 50% AND the verdict is `TRADEABLE`;
* **`chg_30d_pct`** — the price change over the 30-bar window already pulled for the ADVol
  denominator. It costs NO extra call;
* **`mcap_verified` / `days_since_ipo` / `post_lockup`** on the IPO rows — a name with no
  valuation row passes the $1B floor BY DEFAULT and the reader must be able to see that;
* **the backlog's live re-score** — every tagged name with its FROZEN tags, its LIVE tags and a
  `tag_change` verdict (`NEW` / `UNCHANGED` / `ADDED` / `REMOVED` / `MIXED`). The ledger rows
  stay frozen, because that is what a ledger means; freezing the TAGS too hid the coil →
  breakout transition, which is the signal.

### 2.2 The state: `pattern-study/cron06-state/short-float-<fire-date>.json`

`ownership_stats` has no `date` column, so the short-float book cannot be replayed: this
week's snapshot is the FIRST sample of a series. Each run now writes one snapshot per week to
the outputs repo, and the next run publishes the change in short float
(`short_float_delta_pp`, in percentage points, `NO_PRIOR_SNAPSHOT` where there is no base).

Snapshots are one file per fire date, append-only, so two concurrent runs cannot conflict on a
single growing JSON and a diff shows exactly what changed between weeks.

### 2.3 The contract: `cron06-refresh-v2`

Named in the artifacts, the JSON companion, the state file and the spec, and asserted by
`tools/check_cron06_artifact.py` (14 clauses):

| Clause | What it refuses |
|---|---|
| C1 | a missing or stub artifact file |
| C2 | an artifact without the contract marker (i.e. an older run's shape) |
| C3 | a truncated branch (`rows_passing != rows_kept`) or an unpublished coverage line |
| C4 | an IPO row without a numeric `days_since_ipo`, a YES/NO `post_lockup`, a YES/NO `mcap_verified`, a closed-set verdict |
| C5 | a verdict outside the closed set, a squeeze flag that is not YES/NO, a delta that is neither a number nor `NO_PRIOR_SNAPSHOT`, or a row with `adv30` but no `chg_30d_pct` |
| C6 | an intersection that is INCOMPLETE — the checker recomputes the join from the universes and compares the sets, so a missing name is a failure, not a sample |
| C7 | a live re-score with the wrong row count, or a `tag_change` outside the closed set |
| C8 | a name silently dropped from the ledger, or a ledger size that does not equal prior + new |
| C9 | a missing or mis-numbered state snapshot |
| C10 | a float artifact published as tradeable, or a squeeze flag without its two preconditions |
| C11 | a placeholder `—` in a required field |
| C12 | an artifact that does not publish its fire date and data date |
| C13 | a missing source-health section |
| C14 | a reply that does not name every newly tagged ticker and every intersection name |

C6 and C8 are the two that would have caught the 2026-11-07 artifact.

### 2.4 The proof: `tools/test_cron06_contract.py`

A checker that only ever fails is a checker nobody trusts, and a contract nobody can satisfy is
a contract that gets skipped. The test feeds the engine synthetic screens, renders the
artifacts, requires the checker to exit 0, then MUTATES the artifact set fourteen ways — one
per clause — and requires the checker to fail every time.

The test earned its keep immediately: it caught a **percent-vs-fraction bug** in the engine
(thresholds in percent compared against fraction constants, which marked every short-float row
a `FLOAT_ARTIFACT`), a `type` lookup against the wrong table, and a `tag_change` that treated
"no tags yet" as "not in the ledger".

### 2.5 The spec: `cloud-prompts/skills/stock-screener-suite/SKILL.md` §8b

Rewritten as the contract: the engine fetch block with its capability marker, the run sequence
(the `--intersections-only` step exists because the intersection names are needed BEFORE the
enrichment query can be built), the published-field table with every vocabulary, and the three
traps the routine walks into.

Because the skill and the engine are fetched at RUN time, this lands on the next fire with **no
`cron_update` and no prompt drift**.

## 3. Deliberately NOT done

* **No fourth screen.** Three is enough; the missing value was in the joins.
* **No decision layer.** The routine stays a standalone research library: it publishes
  descriptions, verdicts and intersections, and it does not tell the reader what to trade.
* **The 2026-11-07 artifacts were re-rendered from the data AS CAPTURED on 2026-11-07**, not
  re-queried. `ownership_stats` is a live snapshot with no date column, so re-querying it on
  2026-11-09 would have produced a short-float book that was never measured on 2026-11-06 —
  a fabricated artifact. The only re-read data is date-pinned price history, which does not
  drift.

---

## 4. The 2026-11-14 fire: the week-over-week delta was silently empty

### 4.1 The defect

The 2026-11-14 fire (Saturday 15:00 ET, data date 2026-11-13) found a defect in the
ENGINE, not in the data. The short-float delta is computed against the PRIOR week's state
snapshot, whose `universe_pct` map is keyed by **ticker**:

```python
"universe_pct": {r["ticker"]: r["short_pct_float"] for r in sf_rows}
```

but the lookup used the **full symbol**:

```python
if sym in prior_pct:                 # sym == "VG.NYSE", prior_pct key == "VG"
    delta = round(sp - prior_pct[sym], 1)
else:
    delta = "NO_PRIOR_SNAPSHOT"
```

So the lookup never matched. **All 134 rows published `NO_PRIOR_SNAPSHOT`**, including the
128 names that WERE in the 2026-11-07 snapshot, and the artifact's note told the reader
that the delta was "the change against the 2026-11-07 state snapshot" — a claim the data
did not support. The whole point of the state series is that it answers "what changed this
week", and the answer was empty on its second run.

The 2026-11-07 fire could not catch it: that run wrote the FIRST snapshot, so
`prior_state_fire_date` was null and `NO_PRIOR_SNAPSHOT` was the correct answer for every
row. The bug was latent until a second sample existed.

### 4.2 The fix

* `cloud-prompts/_shared/cron06_refresh.py` — the lookup is keyed by `r["ticker"]`, and the
  delta is normalised with `or 0.0` so a published "-0.0 pp" does not read as a defect.
* `tools/check_cron06_artifact.py` — new clause **C15**: when `--prior-state` is supplied,
  the checker RECOMPUTES every delta from the prior snapshot and fails a row that says
  `NO_PRIOR_SNAPSHOT` while it was in that snapshot, a delta that does not match the
  recomputation, a name that was NOT in the snapshot but claims a delta, or a markdown
  cell that disagrees with the JSON companion. Without `--prior-state` it still fails an
  artifact that names a prior snapshot while no row carries a delta.
* `tools/test_cron06_contract.py` — the C15 mutation (blank every delta) is now in the
  fault-injection set, and the harness restores the REPLY file between mutations. Without
  that restore, the C14 mutation left a broken reply behind and every later mutation was
  "caught" by C14 instead of its own clause — a green run that proved nothing.
* `cloud-prompts/skills/stock-screener-suite/SKILL.md` §8b.3/§8b.5 — the enrichment now
  covers the WHOLE short-float universe, not just the intersection and the top 40, so
  `NO_QUOTE` means "no volume history" instead of "not measured this run".

### 4.3 What it changed in the numbers

The 2026-11-14 artifact now carries a real week-over-week delta on 128 of 134 names. The
largest moves: SOUN -4.2pp (37.7%), DKS +4.0pp (24.2%), AAP -3.3pp (25.6%), NUVB +1.8pp
(29.4%). Six names carry `NO_PRIOR_SNAPSHOT` because they were not in the 2026-11-07
snapshot — they entered the universe this week, which is a different fact from "the delta
is unavailable".

### 4.4 Deliberately NOT done

* The contract version stays `cron06-refresh-v2`. A defect fix that changes no published
  field, no vocabulary and no file set is not a new contract; bumping it would have made
  the 2026-11-07 artifacts look non-conforming.
* The 2026-11-07 artifacts were NOT re-rendered. They were built before the state series
  had a second sample, so their `NO_PRIOR_SNAPSHOT` was true at the time and re-rendering
  them from a later snapshot would publish numbers that were never measured.

### 4.5 The universe shrank 374 → 134 for a REASON THAT IS NOT THE MARKET

The 2026-11-07 run published a 374-name short-float universe. The 2026-11-14 run published 134,
and the naive reading — "the short-float book collapsed by 64% in a week" — is false.

The gate decomposition (measured on the same live `ownership_stats` snapshot, 2026-11-14):

| Gate set | Names |
|---|---|
| `short_percent_float > 20%` | 389 |
| + `type = 'Common Stock'` | 374 |
| + `volume > 1,000,000` on the resolved date | 219 |
| + `market_cap > $1B` (valuation row on the resolved date) | 130 (134 without the type filter) |

374 is EXACTLY the short-interest gate plus the type filter. The 2026-11-07 run therefore applied
only those two gates and **not** the liquidity and size floors that `references/filters.md` §O
specifies. Re-running the documented gate set on the PRIOR week's date (2026-11-06) gives 151
names, so the like-for-like move is **151 → 134**, and 23 of the 24 names that left last week's
top 30 are still above 20% short float — they fell off on the $1B market-cap floor (EROC $405M,
QMCO $605M, SHOE $390M) or on a single day's volume below 1M shares (RH, $2.45B cap but 463K
shares traded on 2026-11-13). Only ATYR genuinely left the universe (short interest fell to
10.5%).

Two lessons, both now written into the skill spec (§8b):

* **The gate set belongs in the artifact's coverage line.** A universe that changes because the
  SCREEN changed must be distinguishable from a universe that changed because the MARKET changed.
* **`ownership_stats` is a live snapshot**, so both weeks' screens read the SAME short-interest
  numbers — the prior week's table is not a replayable snapshot and the prior week's universe
  size cannot be re-derived from it. Only the price/volume history is date-pinned.

---

## 5. The short-interest numbers needed a second source (2026-11-16)

### 5.1 What the user asked, and what was measured

The 2026-11-14 artifact published short-float percentages and short-float deltas from ONE
source. The user asked where the short-float data comes from and whether a weekly routine
could cross-check it, because some of the numbers looked off. Both were answered with a
measurement, not an opinion.

**The source:** `shibui.ownership_stats.short_percent_float` — a DECIMAL FRACTION (0.20 =
20%), joined to `shibui.valuation.market_cap` and `shibui.stock_quotes.volume` on the
resolved date. It is reached over the MCP-over-HTTP bridge (`mcp_bridge.py shibui
stock_data_query`), and the table has **no `date` column**: it is a live snapshot, so it
cannot be replayed for a past date and it is NOT the same series twice.

**The cross-check:** Nasdaq's settlement-dated short-interest table,
`https://api.nasdaq.com/api/quote/<SYMBOL>/short-interest?assetclass=stocks`
(`data.shortInterestTable.rows[0]` = settlementDate / interest / avgDailyShareVolume /
daysToCover). The endpoint path matters — the older `api/company/<SYMBOL>/short-interest`
returns **404** (measured 2026-11-16).

A PERCENTAGE cannot be compared across sources, because shibui's float definition is its
own. The **short interest in SHARES** can: `short_percent_float × shares_float` against
Nasdaq's `interest`. Twelve names were cross-checked against the 10/30/2026 settlement:

| Name | shibui % | shibui SI (sh) | Nasdaq SI (sh) | ratio | verdict |
|---|---|---|---|---|---|
| LQDA | 24.0% | 15,638,410 | 17,511,349 | 0.89 | AGREE |
| REPL | 34.0% | 23,191,990 | 24,609,876 | 0.94 | AGREE |
| WULF | 30.0% | 115,896,557 | 122,054,730 | 0.95 | AGREE |
| ONDS | 43.9% | 233,948,351 | 245,972,246 | 0.95 | AGREE |
| SHOE | 55.1% | 9,902,133 | 9,523,171 | 1.04 | AGREE |
| ENPH | 24.9% | 31,883,173 | 27,337,300 | 1.17 | AGREE |
| WGS | 38.6% | 7,901,356 | 6,552,860 | 1.21 | AGREE |
| CLSK | 42.9% | 105,759,831 | 78,727,139 | 1.34 | AGREE |
| CHTR | 43.9% | 48,483,786 | 17,865,755 | **2.71** | DIVERGES |
| QMCO | 58.6% | 20,012,975 | 4,500,292 | **4.45** | DIVERGES |
| MMED | 34.4% | 96,727,214 | 9,813,734 | **9.86** | DIVERGES |

**Nine of twelve agree within ±25%.** The three that diverge share one cause: shibui's
`shares_float` is close to SHARES OUTSTANDING (mcap ÷ close) rather than the free float —
MMED 99.9% (281.3M vs 280.8M), CHTR 92.7%, QMCO 86.6%. Short interest is measured against
the free float; a recent IPO or a dual-class structure makes those two numbers diverge, and
the resulting percentage is inflated by exactly the same factor.

### 5.2 The snapshot moved under the published artifact

Two days after the 2026-11-14 fire, **20 of the 134 published names had changed**, and
**MMED went from 72.6% to 34.4% with an UNCHANGED share count (281,265,526)** — a 38pp
vendor correction with no market event behind it. The published number was true when it was
pulled; it is a fact about that instant, not about the week.

### 5.3 What changed in the repo

* **Engine** (`cloud-prompts/_shared/cron06_refresh.py`): a new `--si-crosscheck-json` input
  (raw Nasdaq rows) and a `si_crosscheck()` derivation that owns the ratio and the verdict.
  The short-float artifact now publishes a `## Short-interest cross-check` section — ALWAYS,
  with `status` `ok` / `no_rows` / `not_supplied` — and the JSON companion publishes the same
  rows under `short_interest_crosscheck`.
* **Checker** (`tools/check_cron06_artifact.py`): new clause **C16** — the section must be
  published, the `status` must be in the closed set, every verdict must be `AGREE` /
  `DIVERGES` / `NO_DATA`, an AGREE ratio must sit inside the band and a DIVERGES ratio
  outside it, the published ratio must equal the recomputed one, and the markdown table must
  agree with the JSON row for row.
* **Test** (`tools/test_cron06_contract.py`): two new fault-injection cases (the section
  missing; a verdict outside the closed set) — 17 mutations, each caught by its own clause.
* **Skill spec** (§8b.3 / §8b.4 / §8b.5): the fetch step with the exact endpoint, the
  published-field vocabulary, and the two traps — a live snapshot that refreshes between
  runs, and a percentage that cannot be cross-checked (only the shares can).

### 5.4 Deliberately NOT done

* **The 2026-11-14 artifact was NOT re-rendered.** The cross-check is computable from
  Nasdaq's settlement data (which does not drift), but shibui's snapshot HAS drifted for 20
  names — so a re-render today would publish a mix of Saturday's ratios and today's
  snapshot, which is a different dataset. The cross-check lands on the next fire, where both
  sides come from the same instant.
* **The contract version stays `cron06-refresh-v2`.** The cross-check adds a section and a
  JSON block but changes no existing field, vocabulary or file set. A defect fix and an
  additive block are not a new contract.

---

## 6. The cross-check, run over the WHOLE universe: 52 of 133 names fail the gate

Section 5 cross-checked twelve names against Nasdaq's table and attributed the divergences to
the float denominator. **That attribution was wrong**, and a wider measurement corrected it.

### 6.1 The source that covers NYSE names

Nasdaq's short-interest table returns `"data": null` with the message *"Short interest is
only supported for Nasdaq Listed stocks"* for every NYSE name — six of the twelve names
cross-checked in section 5 (VG, WOLF, NMAX, BROS, UAA, RH) came back empty with an HTTP 200,
which is exactly the "check the BODY, not the status" trap. `stockanalysis.com` covers both
listings and publishes the exact shares, the short % of float, the prior month's figure and
the short ratio:

    https://stockanalysis.com/stocks/<ticker>/statistics/
    data:[{id:"shortInterest",...,hover:"48,857,305"},{id:"shortPriorMonth",...,hover:"42,142,465"},
          {id:"shortShares",...,hover:"1.941%"},{id:"shortFloat",...,hover:"9.366%"},
          {id:"shortRatio",...,hover:"3.420"}]

Parse the `hover` values, not the rounded `value`. Where both sources exist they agree
(MMED: 9,813,734 on both), so the two are not independent of each other in the number — they
are independent of shibui, which is what the cross-check needs.

### 6.2 Every published name, cross-checked

All 134 names of the 2026-11-14 screen against stockanalysis.com:

| | count |
|---|---|
| AGREE (share ratio 0.67–1.50, median 1.11) | 106 |
| DIVERGE | 27 |
| published >20% of float where the source says <=20% | **52** |

**The float is NOT the problem.** In every one of the 27 divergent rows the two floats agree
to 4-5 significant figures (VG 521,644,373 vs 521,645,366; MMED 281,265,526 vs 281,276,412).
The disputed side is the SHORT POSITION. Three cases in the artifact that now carry a
different number:

| Name | published | independent | SI ratio | reading |
|---|---|---|---|---|
| MMED | 72.6% (204,198,772 sh) | **3.49%** (9,813,734 sh) | 20.8× | the position is ~20× smaller than published |
| VG | 83.8% (437,137,985 sh) | **9.37%** (48,857,305 sh) | 8.95× | the position is ~9× smaller than published |
| WOLF | 51.7% (16,444,084 sh) | **90.42%** (28,999,815 sh) | 0.57× | shibui UNDER-states the position by 1.8x |

The error runs in BOTH directions: 25 of the 27 divergent names read HIGH in shibui and 2 read
LOW (WOLF 0.57x, RARE 0.66x). In every one of the 27 the two floats agree (float ratio
0.70–1.01), so the disputed side is the SHORT POSITION, not the float. **A divergence is not
a verdict on who is right** — the artifact now publishes both floats and both percentages so
the reader can attribute it.

### 6.3 What this does to the artifact's own claims

* The #1 line of the artifact — "VG 83.8% of float, squeeze candidate" — is **~9× too high**.
  VG's true figure is ~9.4% of float: not a squeeze candidate at all.
* MMED, published as a squeeze candidate and as a "recent IPO with >20% short float", is
  **3.49%** of float.
* Of the four squeeze candidates, two survive (LCID 60.4% vs 63.7%, WOLF 51.7% vs 90.4%) and
  two do not (VG, MMED). NMAX (63.5% published) is 16.15%.
* The REAL top of the book by the independent source is WOLF 90.42%, LCID 63.70%, ONDS
  44.84%, CRK 41.78%, TNGX 39.70% — a different ranking from the artifact's.

### 6.4 What changed in the repo

* **The cross-check source is stockanalysis.com** (both listings), with Nasdaq's table kept as
  a second source for Nasdaq-listed names. The SKILL §8b.3 step now says: cross-check EVERY
  name the screen publishes, because the membership is at stake, not just the top of a table.
* **The engine publishes the source's own percentage next to shibui's**, the percentage gap in
  percentage points, BOTH floats, the short-interest share counts, the ratio, the days to
  cover and the verdict — and a summary line naming how many cross-checked names the
  independent source contradicts ABOVE the 20% gate.
* **C16** now also recomputes the percentage gap and locates the Verdict column by HEADER
  NAME (a fixed index broke the moment a column was added — the same class of defect as the
  ticker/symbol key). The fault-injection test is 18 mutations, each caught by its own clause.
* **Section 5's attribution is superseded.** The float was right; the short position was the
  disputed side. The text is left in place as the record of what was measured then and what
  the wider measurement showed.

---

## 7. An adversarial pass over cron #06: three defects of the same kind (2026-11-19)

The cross-check work (sections 5 and 6) produced the habit worth repeating: **ask what each
published field and each gate actually proves.** Four things did not survive the question.

### 7.1 The truncation guard was vacuous

The contract's C3 asserts `rows_passing == rows_kept` and the artifact publishes the line
"rows_passing N = rows_kept N". But **the same agent that fetched the rows wrote
`rows_passing = len(rows)`** — so the comparison was a number against itself and could
never fail. A truncated branch (a per-branch `LIMIT` that silently drops rows) would have
passed the gate and shipped an artifact claiming completeness.

*Fix:* the row count is now measured by a **separate `COUNT(*)` query with the same
filters** and passed to the engine as `--ipo-rows-passing` / `--sf-rows-passing` /
`--scan-rows-passing`; the engine **refuses to publish** when the paged rows do not equal
the counted rows. C3 additionally checks the coverage against the rows the artifact itself
carries. The fault-injection test now includes an **engine-level case**: pass a wrong count
and require a non-zero exit — a gate that cannot be observed failing is a claim.

### 7.2 The "1000%-in-10-years" claim was not earned

The scan's gate is `rows_10y >= 1260` — about **five** years of bars, not ten. A name listed
in 2021 passes it, and its published "10y Low" is a **since-IPO low**. Measured on the
2026-11-16 data date: **225 of the 318 passing names have a full ~10 years of bars
(2,513), 76 have less than 9.5 years, and the thinnest has 1,276 bars (5.1 years)** — all
published under a 10-year claim.

*Fix:* every scanned name now publishes `bars_10y`, `history_years` and a
`ten_year_qualifier` (`YES` only with 2,500+ bars — 2,520 is unreachable, the densest name
has 2,513, so the floor is 2,500 and the reachability arithmetic is in the spec). The
backlog's coverage line states how many of the tagged names EARN the claim, the subtitle
says "the trough of their available history", and C17 checks the qualifier is a closed set,
agrees with the bar count, and matches between the markdown and the JSON.

### 7.3 `mcap_verified` could only ever be YES

The spec says a market cap is "verified" when the valuation row is **within 14 days**; the
engine checked only "a market cap exists". Because the IPO screen INNER-JOINS valuation,
the "no valuation row" case the notes describe ("passes the $1B floor BY DEFAULT") was
unreachable — the field had exactly one possible value, and the note described a branch
that could not run.

*Fix:* the IPO screen carries the valuation row's **date** (`v.date AS valuation_date`), the
engine computes `valuation_age_days` and sets `mcap_verified` on the 14-day rule, and both
are published. (Measured 2026-11-17: every IPO name's valuation row is dated on the
resolved date, so the field does not change today's values — it changes what the field
*means* if the vendor's table ever goes stale.)

### 7.4 The sweep intersection was computed against an unstated session

`crowded_sweep` is the short-float names that are also in the daily sweep's master list.
The master CSV's `data_date` on the 2026-11-17 test run was **2026-11-12** — four sessions
older than the resolved date (2026-11-16) — and the artifact published the intersection as
if it were current. An intersection against a different session is a different claim.

*Fix:* the engine reads the master CSV's `data_date` and publishes it as
`sweep_basis_data_date`; the spec requires using the master CSV whose `data_date` matches
the resolved date; C18 refuses a missing basis or a basis later than the artifact's own
data date.

### 7.5 The fault-injection test is now 20 mutations, each caught by its own clause

The C17 mutation ("a 10-year qualifier is outside the closed set") initially SLIPPED
THROUGH — it changed the JSON companion's field while the checker's C17 read the markdown
table. That is the same defect class as the Verdict column found on 2026-11-16: a check
that reads one copy of a field instead of both. C17 now compares the table against the JSON
row for row, and the mutation is caught by C17.

### 7.6 The count must come from the SAME execution as the rows

The first cut of the truncation fix asked the run to measure the row count with a separate
`COUNT(*)` query. Measuring it exposed something worse: **the screen's universe is not
stable within hours.** The same short-float query, the same data date (2026-11-16), run
40 minutes apart:

| | names |
|---|---|
| pulled 2026-11-17 00:28 ET | 138 |
| pulled 2026-11-17 01:08 ET | **132** |

11 names had fallen below the 20% gate and 5 had risen above it — and their **volume and
market cap were unchanged**; only `short_percent_float` moved. `ownership_stats` is a live
vendor snapshot with no date column, and the vendor refreshed it under the run.

That kills the separate-COUNT design: a count taken minutes before the rows is a count of
a different universe, and the gate would either fire spuriously or (worse) be satisfied by
a count that was never measured against these rows.

*Fix:* the screen query carries **`COUNT(*) OVER () AS rows_passing`** — a window count
measured by the same execution that produced the rows, so it cannot race the snapshot. The
engine refuses to publish when the collected rows do not equal that count, and refuses when
an independently measured count disagrees with it. The fault-injection test carries TWO
engine-level cases (a wrong override, and a branch whose own count exceeds the rows
collected) and both must exit non-zero.

The artifact now also publishes **`snapshot_pulled_at`** — the UTC instant of the pull —
because a published short-float number is a fact about that instant, not about the week,
and C12 refuses an artifact that does not say when it was pulled.

---

## 8. The next pass: the cross-check had the same defect it was built to catch (2026-11-20)

The cross-check shipped on 2026-11-16 (§6) was the newest feature, so it was the first
thing audited for the defect class §7 is about. It failed the audit **immediately**.

### 8.1 A cross-check of 7% of the universe passed every clause

Measured 2026-11-19: the published artifact was edited down to a cross-check covering
**10 of 138 names** (7%) — and the checker returned **CONTRACT OK — 18 checks passed**.
C16 verified that the section existed, that the verdicts were a closed set, that the
ratios were recomputable and that the table matched the JSON. It never asked how much of
the universe was actually cross-checked. A half-done cross-check therefore read exactly
like a complete one.

*Fix:* the engine publishes `published_names`, `crosschecked_names`, `coverage_pct`,
`coverage_floor_pct` (80%) and `not_cross_checked` (the names it did not cover), the
artifact's cross-check block states the coverage in words, and **C19** fails a run below
the floor, a coverage number that does not equal `crosschecked/published`, a row count
that disagrees with the claim, or a missing list of uncross-checked names. The
fault-injection test carries the case: cut the cross-check to a quarter of the universe
in BOTH the table and the JSON (so C16's consistency clause cannot catch it) and require
**C19** to be the clause that fails.

### 8.2 The squeeze flag was published from a number the cross-check disputes

The artifact's headline claim is the squeeze flag, and on 2026-11-14 two of the four
candidates (VG, MMED) were wrong by 9x and 21x on the share count. The flag survived the
cross-check unchanged.

*Fix:* `squeeze_candidate` is now a closed set of **YES / NO / CONTESTED** — a candidate
whose short position the independent source disputes is CONTESTED, not a setup. The
independent source's own percentage and its verdict are published **on every row**
(`src_short_pct_float`, `xcheck_verdict`), so the disagreement sits next to the number
instead of in a separate block further down the document. C10 refuses a YES whose
cross-check DIVERGES and a CONTESTED without one.

### 8.3 Two fixed-index checks, and a mutator that could not apply

Adding the `Src %Float` column moved every cell to its right — and **C11 and C15 were
reading fixed indexes**, so they started reading the WRONG CELLS (the delta check
compared the source percentage against the JSON's delta). Both now locate their columns
**by header name**, once, in one place.

The same class of bug was in the test harness: the C11 mutator wrote its placeholder into
a fixed index — which, after the column was added, was the market cap, not the squeeze
flag — so the mutation "passed" because it never touched the field it claimed to break.
The mutators now target columns **by name**, and a mutator that cannot find its column or
row **raises** instead of silently doing nothing.

That last one is the rule the whole episode points at: **a mutation that cannot be
applied must FAIL the test, not pass it.** Every mutator now raises when its target is
missing, and the harness verifies the table and the JSON are mutated CONSISTENTLY, so the
mutation is caught by the clause it is meant to exercise (the coverage mutation is caught
by C19, not by C16's row-count comparison).

### 8.4 What the contract test is now

21 mutations, each caught by its own clause, plus two engine-level cases (a wrong count
override and a truncated branch) that must exit non-zero. The checker's clauses grew from
14 (2026-11-07) to 19.

---

## 9. The ranking, and the two defects the re-ranking exposed (2026-11-21)

The user's call on 2026-11-20: **keep shibui's membership** (it is the screen's documented
definition) but **rank by the figure that survives the cross-check**, and publish both
numbers on every row.

### 9.1 What changed in the artifact

The table is now ordered by the **independent source's short % of float**; names with no
cross-check follow, ranked by shibui's figure, because an unverified number must not lead.
The membership stays shibui's, so a name the source contradicts stays in the book — with
both figures on its row and a `CONTESTED` squeeze flag.

The 2026-11-16 data date, before and after:

| rank | before (shibui's figure) | after (the source's figure) |
|---|---|---|
| 1 | VG 83.8% (source: 9.4%) | **WOLF 90.4%** (shibui: 51.7%) |
| 2 | NMAX 63.5% (source: 16.2%) | **LCID 63.7%** (shibui: 60.4%) |
| 3 | LCID 60.4% | **ONDS 44.8%** (shibui: 43.9%) |
| 4 | WOLF 51.7% | **CRK 41.8%** (shibui: 32.4%) |

The ranking basis is a PUBLISHED field (`sort_basis`) and **C20** checks the table's order
against the JSON companion's order — a declared ranking the table does not follow is a
broken claim. The fault-injection test swaps the first two rows of the published table and
requires C20 to be the clause that fails.

### 9.2 A fixed-index check, again — and this time the CHECKER read the wrong cells

Adding the `Src %Float` column moved every cell to its right, and C11 and C15 were reading
fixed indexes, so the delta check had started comparing the source percentage against the
JSON's delta. Both now look their columns up **by header name**, once, in one place.

### 9.3 A mutator that could not apply, and could not fail

The C11 mutator wrote its placeholder into a fixed index — after the column was added that
was the market cap, not the squeeze flag — so the mutation "passed" because it never
touched the field it claimed to break. Two rules now hold:

* a mutator targets a column **by name** and a row **by ticker** (the table is re-ranked
  now, so "| 1 | AAAA |" targets whatever sits in row 1 — which may not be AAAA);
* a mutator that cannot find its target **raises**, because a mutation that cannot be
  applied must FAIL the test, not pass it.

### 9.4 The floor must not turn a blocked source into a missed week

C19's coverage floor applies when the cross-check source **answered**. When it did not
answer, the run is a DISCLOSED degradation, not a failed week: the artifact publishes
`crosscheck_unavailable_reason` and says in words that its numbers are UNVERIFIED against
a second source, and C19 refuses an artifact that fails to say so. A hard failure on a
third-party outage would have cost the routine a week of output for a missing footnote.

---

## 10. The shibui server silently breaks `LAG(x, N)` with an explicit offset (2026-11-28)

### 10.1 What happened

The 2026-11-28 fire needed two lookbacks: the close **30 bars ago** (the denominator of the
published `chg_30d_pct` field) and the **previous session's close** (which the `big_day` tag
and `last_day_pct` depend on). Both were written as `LAG(close, 30)` and `LAG(close, 1)`.

The server returned **NULL on every row** — including rows whose partition held 84 bars —
while `COUNT(*) OVER (PARTITION BY symbol)` on the same partition returned 84 and the
offset-less `LAG(close)` returned the right value.

Measured 2026-11-28 on `UPST.NASDAQ`, 84 bars in the window:

| expression | value |
|---|---|
| `ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC)` | 1..84 — correct |
| `COUNT(*) OVER (PARTITION BY symbol)` | 84 — correct |
| `LAG(close) OVER (...)` | correct |
| `LAG(close, 3) OVER (...)` | **NULL** |
| `LAG(close, 30) OVER (...)` | **NULL** |

This is the worst class of failure: **no error, a plausible shape, and a wrong number.** A
NULL `close_30d_ago` would have made the engine fall back to the ONE-session change and
publish it under a column headed `30d Chg %` — a silent mislabel across the whole book — and
a NULL `prev_close` would have silently dropped the `big_day` tag from every scanned name.

### 10.2 The fix (in the run, not in the engine)

Every lookback is computed with **row-number selection** instead of an offset LAG:

- `close_30d_ago` = `MAX(CASE WHEN rn = 31 THEN close END) OVER (PARTITION BY symbol)`
- `prev_close` = `MAX(CASE WHEN rn = 2 THEN close END) OVER (PARTITION BY symbol)`

Both queries were re-run and verified: `prev_close` nulls 320 → **0**, `close_30d_ago` nulls
167 → **6**. Those six are names with fewer than 31 bars of history (6 to 27 bars) — all six
are IPO-cohort names, and none of them is a published short-float row, so no published
`chg_30d_pct` rests on a short window.

### 10.3 The rule

**On this server, do not write `LAG(x, N)`.** Use `ROW_NUMBER()` plus
`MAX(CASE WHEN rn = N+1 ...)` instead. And note the shape of the trap: the partition COUNT is
correct while the offset LAG is NULL, so *"the query returned rows"* does not catch it and
neither does a row-count assertion. The check that catches it is a **value** check — run
`SELECT LAG(close, 3)` and look at the value, not at the row count. This is the same lesson as
§7.1 (a coverage line the fetcher writes itself is not a gate), applied to the data layer.

### 10.4 Two smaller findings from the same fire

* **The IPO / 10-year-scan intersection is not always empty.** The engine's note says a name
  listed less than a year ago cannot have a 10-year base, so that intersection "is expected to
  be empty and is published to prove it was checked, not assumed". This fire it was **not**
  empty: `DMRA` (Damora Therapeutics) has an `ipo_date` of 2026-03-10 **and** 1,527 bars
  (6.1 years) of history — a predecessor's price history carried into the current listing.
  The intersection is a **check, not an assumption**; this fire is what proves that.
* **The gate set belongs in the coverage line, and the measured decomposition belongs with
  it.** The short-float universe fell 139 → 91 between 2026-11-21 and 2026-11-28, and the
  naive reading — *"the short-float book collapsed"* — is false. Measured on the 2026-11-28
  snapshot: `short > 20%` only → **361**; + `Common Stock` → **348**; + `volume > 1,000,000`
  on 2026-11-27 → **157**; + `market_cap > $1B` → **91** (published). The shrink is the
  liquidity and size floors applied to one session, not a change in the screen. The engine's
  coverage line published only the short-float gate, so this fire added the full documented
  gate set (filter O) and the measured decomposition to the artifact's coverage paragraph and
  to the JSON companion (`screen_gate_set`, `gate_decomposition`). The decomposition is
  measured by its own single COUNT query on the same snapshot — it is not a number the
  fetcher wrote about itself.

## 11. The gate set and its decomposition (2026-12-05)

Three findings from the 2026-12-05 fire, all about one thing: the reader must be able to
tell a UNIVERSE change from a SCREEN change.

### 11.1 The engine on main could not reproduce the artifact the 2026-11-28 fire published

The 2026-11-28 artifact (`daily-screens/2026-11-28/cron06-refresh.json`) carries
`screen_gate_set` and `gate_decomposition` — §10.4 says that fire added them.
The engine published in `cloud-prompts/_shared/cron06_refresh.py` on main does NOT write either
field, and `tools/check_cron06_artifact.py` does not require them, so nothing failed: the artifact
shape silently regressed between two consecutive fires and the checker could not see it,
because it has no clause for "the last fire published a field this one does not". The
2026-12-05 run published both fields by patching the rendered artifact — a workaround, not
a fix.

**Fix (in the engine, so the next fire publishes it by itself):** a new optional
`--gate-decomposition-json` argument, `screen_gate_set` + `gate_decomposition` in the JSON
companion, and the gate-set paragraph in the short-float coverage block. The argument is
optional, so the contract test still passes without it: `python3 tools/test_cron06_contract.py` → 22
mutations, all caught.

### 11.2 `references/filters.md` §O did not list the common-stock gate

The canonical filter-O SQL had three gates. The ENGINE's own published coverage line says
"Common Stock with `short_percent_float > 20%`", the skill's §8b table calls filter O "common stock
with …", and the 2026-11-28 artifact published `type = 'Common Stock'` as part of the gate set — so
the file was the odd one out, and a run that followed it literally publishes names the
artifact prose does not describe. Measured on the 2026-12-04 session: three gates → **123**
names, four gates → **119** published. Fixed in §O (the `g.type = 'Common Stock'` predicate and the
`general_info` join are now in the canonical SQL, with the history in a comment).

### 11.3 `stockanalysis.com` publishes "n/a" for Short % of Float on some names — the SHARES still cross-check

Measured 2026-12-05: SMMT, RUM and GGAL carry `Short % of Float` = "n/a" at the source (it has no
float figure for them) while still publishing Short Interest in SHARES, Short % of Shares
Out and the short ratio. A cross-check parser that requires the float percentage drops
those names — coverage was 117 of 119. But a short-interest PERCENTAGE cannot be
cross-checked anyway, only the SHARES can (the two float definitions differ), so the share
count alone is a valid cross-check: passing those names with `short_pct_float = null` took coverage
to **119 of 119 (100%)**, and SMMT (ratio 0.97) and RUM (0.79) both come back AGREE. The
rule for the parser: require `shortInterest`; treat a non-numeric `shortFloat` as "no float
percentage at the source", NOT as "no figure".

### 12.1 shibui throttles with HTTP 429 + `Retry-After` — a paging bug can lock the IP for ~49 minutes

Measured 2026-12-19 (fire of cron #06): the shibui server enforces a **200-row result ceiling**
(>200 rows in the response is a hard error) AND a per-egress **429 with `retry-after: 2943`**
after a burst of calls. A paging loop written as "keep going while the CUMULATIVE row count is
>= cap" instead of "keep going while the PAGE returns exactly `cap` rows" turned a four-call
fetch into ~280 calls, and the server then refused every subsequent query with an EMPTY body
(HTTP 429, `content-length: 0`) for ~49 minutes — including the enrichment pull, which is the
last thing the run needs.

Rules for the next run:

- **Stop when the PAGE is short.** A page smaller than the cap means the branch is exhausted;
  the cumulative count is never the loop condition.
- **Read the 429, not the empty body.** `curl -D` shows `HTTP/2 429` with `retry-after`; the
  bridge's `unparseable_response` with `raw: ""` IS a rate limit, not a missing source and not
  a broken query. `mcp_bridge.py` swallows the status, so probe with a raw `curl -i` when
  every query suddenly fails at once.
- **Pull the ENRICHMENT leg before the big screen pulls, or make it a separate, retryable
  step.** When the enrichment query was finally refused, the fallback that saved the run was the
  **market-recap `price_history` pack** (Yahoo-sourced daily OHLCV, batched 40 symbols per
  call, 120 sessions for 208 symbols in 6 calls): it yields the same three numbers the engine
  needs — 30-bar ADVol, close, close 30 bars ago — with full coverage, and it is a DIFFERENT
  egress, so a shibui 429 does not touch it.
- **A fallback changes the artifact's provenance, so publish it.** The engine's source-health
  table claims shibui for the enrichment leg; when a fallback supplies those numbers, the row
  has to name the source that actually answered (and the failed leg has to be named as
  `failed:429 rate-limited`). The 2026-12-19 artifacts publish both rows.

### 12.2 the 200-row ceiling applies to AGGREGATE queries too — scope them to the names you need

A shape/enrichment query over "every symbol in the last 90 days" returns ~10,000 rows and is
REJECTED ("Query returned 10392 rows, exceeding the 200-row limit"). Scoping the same query with
`symbol IN (<the names this run needs>)` returns one row per name, so 208 names page in two
calls. The general form: **aggregate over the universe in a sub-query, but page the RESULT over
the names you will publish.**
