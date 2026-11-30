# IMPROVEMENTS — 2026-11-30 — cron #09: the journal coverage, and two branches that are not what they claim

- **Date:** 2026-11-30
- **Routine:** cron #09, the 18:30 ET daily sweep (`cloud-prompts/skills/stock-screener-suite/`)
- **Scope:** the ten sweep branches — what they would have covered of a private 2,967-row historical journal, and where two of them are wrong
- **Measured on:** shibui session `2026-11-27` (the newest ingested session at the time of writing), plus 10 years of daily bars
- **Found by:** reading the sweep's branch definitions against the journal's own historical winners

> **Status.** Four findings. **Three of the four fixes are LANDED on `main`** (2026-11-30):
> the Anticipation coil, the Delayed Entry Point branch, and the small/mid-cap tier of the
> gap-up screen. Finding 4 is a **finding only** — no change to the existing branches is
> proposed. The data behind this document is published in the outputs repo as the
> `operator-journal/` family; the numbers here are copied from that artifact, not from a
> private workspace.
>
> **Landed in:** `cloud-prompts/skills/stock-screener-suite/scripts/screen.py` (the emitters),
> `references/filters.md` (§D2, §K, §U — the specifications), `references/tiering.md` (the
> stylist folding), and `tools/sweep_pipeline.py` (the branch list the pipeline fetches).

## The measurement

A private journal of setups that worked — 2,967 entries from 2010 to 2026,
of which 21.0% carry a setup label and 13.4% carry a rating. Joined to daily price history and to
the branch definitions this suite ships with, it answers a question the fleet cannot currently
answer for itself: **would a published screen have covered this entry?**

2,584 of the 2,967 rows carry a matched history and a screen verdict — 1,578 US and 1,006
international across 23 venues. The published view, the archetype vocabulary, the column contract
and the provenance record are in `karizaco/minimax-cloud-outputs` → `operator-journal/`.

**What this measurement is not.** The journal is **winners only**. There is no control group
inside it, so every rate below is a *description* of what the screens matched, not evidence that
they have edge, and every "contamination" figure means "also matched this other archetype", not
"also matched a loser". The fleet's own `derived/setup-journal.csv` — 450 rows, including the
fades and the reversals — is the control that would settle it, and it is **not joined**.

---

## Finding 1 — `K_stockbee_anticipation` implements the opposite of a coil

### The defect

The shipped filter requires the recent range to be **expanding**:

```sql
AND atr_7d / NULLIF(atr_65d, 0) >= 1.05
```

A coil is **contraction**. This branch fires on volatility expansion and calls it anticipation.
Two further legs are missing, and neither is a schema limitation — shibui carries `atr_14` and
full OHLCV:

- **volume dry-up** — today's volume against the 50-day baseline;
- **ADR** — the 20-day average daily range.

### What it cost

Measured on the `2026-11-27` session, against the journal's own winners on the rows where a
label exists:

| | names | % of the US universe | journal's winners caught |
|---|---|---|---|
| **shipped** | **516** | **4.96%** | **1 of 358 (0.3%)** |
| published coil | 25 | 0.24% | — |

A screen that fires on one name in twenty and finds nothing is a market list, not a setup
screen.

### The recommended change

Replace the filter with the published coil, leg by leg. Measured ALONE and CUMULATIVELY on the
same session:

| leg | alone | cumulative | % of universe |
|---|---|---|---|
| ATR contraction `atr_7d / atr_65d <= 1.00` | 669 | 669 | 6.43% |
| base width ≤ 10% | 1,233 | 234 | 2.25% |
| close location ≥ 50% of base | 2,088 | 175 | 1.68% |
| volume dry-up ≤ 0.85× the 50-day baseline | 3,025 | 157 | 1.51% |
| ADR(20d) ≤ 5% | 2,112 | 156 | 1.50% |
| close > SMA50 | 1,593 | 112 | 1.08% |
| **prior advance ≥ 15% over 40 bars** | **642** | **25** | **0.24%** |
| not already fired (day < +4%) | 2,769 | 25 | 0.24% |

**The prior-advance leg is the one that matters** (112 → 25), and it is the published
definition's *first* condition: without it the branch is a quiet-stock screen, not a coil. The
sort key moves with it — `base_width_pct ASC`, the tightest base first.

`references/filters.md` §K stated a third definition, again different from the emitter. Three
definitions of one branch was the defect, so the spec and the emitter were made to agree in the
same change.

**Status: LANDED (2026-11-30).** The emitter, `references/filters.md` §K and the sort key all
carry the eight legs. Re-measured against live shibui on the same `2026-11-27` session, the
branch publishes **25 names** — the number the table above predicts — against the **516** the
old three-leg filter published. `sql_lint.py` and `smoke_test.py` are clean, including the
regression fixture that proves the linter still catches the historical defects.

---

## Finding 2 — the delayed-reaction population has no branch

### The defect

The branch family covers the entry reaction, not the reaction that comes after a base. The
journal carries **118 delayed-reaction rows across 9 label spellings**, and no existing branch
reaches them. The suite's coverage of that archetype was **76.8% from `A_stockbee_4pct` alone** —
and the entries it misses are exactly the ones that moved less than +4% on the day (13 of 82 with
a verified history), because a 4%-breakout branch cannot see a smaller move.

### The shape, measured on shibui

For the 83 delayed-reaction entries that join to shibui:

| leg | pass rate |
|---|---|
| catalyst present (≥10% run-up in the prior 21 sessions) | 79.3% |
| close above the 10-day closing high | 80.5% |
| volume > prior day's volume | 85.1% |
| close in the top 40% of the day's range | 85.1% |
| liquidity floor | 82.8% |
| not up 2 days in a row into the breakout | 71.3% |
| day change ≥ +5% | 74.7% |
| a 3×-volume day in the prior 21 sessions | 55.2% |
| volume ≥ 1.2× ADV30 | 55.2% |

### The recommended change, and the honest number

Four designs were evaluated against the journal on live shibui data, each scored on recall,
contamination on the two adjacent archetypes, **incremental** recall (the entries the existing
seven branches miss), and the number of names it produces:

| design | recall | EP_CLASSIC | BREAKOUT_BASE | incremental | live names |
|---|---|---|---|---|---|
| published-strict (all 8 legs, +5% day) | 23.0% | 19.3% | 16.7% | **0** | — |
| relaxed-move (+3% day) | 32.2% | 20.7% | 20.0% | 2 | 5 |
| **structural (recommended)** | **44.8%** | 23.6% | 23.3% | **2** | **6** |
| loose-scanner (+2% day, no base leg) | 65.5% | 46.4% | 43.3% | 4 | 60 |

The recommended design is **structural**: catalyst present → volume expanding into the move →
close above the 10-day closing high → close in the upper half of the range → not up 2 days in a
row. **No minimum % change**, deliberately: requiring a big day is exactly what
`A_stockbee_4pct` already does, and the entries this branch is *for* are the ones that moved
less than +4%.

The loose-scanner is the trap. It has the best recall of the four and the worst contamination by
a factor of two — a third of its output is the adjacent archetype it was supposed to be
distinguished from.

**Incremental recall is 2 names.** The existing seven branches already cover **72%** of the
delayed-reaction entries, and no design expressible in daily bars adds more than 4. That is the
finding, not a failure of the branch: a delayed reaction is a *multi-day* structure — catalyst →
base → breakout — and what survives a daily-bar window function is "a move on volume in a stock
that ran up recently", which the suite already finds. The branch earns its place by being the
only screen that does **not** require a big day, not by being precise.

**Status: LANDED (2026-11-30)** as the branch **`U_stockbee_dep`**, specified in
`references/filters.md` §U. The letter is `U` and not `L` because `references/filters.md` §L is
already the separate 3:55 PM reversal scan, and this suite ties a branch's id letter to its
specification's section letter. Live shibui, `2026-11-27`: the branch publishes **6 names**,
the number the structural design was measured at. It sorts by `vol_vs_adv30 DESC` — the
strongest volume expansion into the move, not the size of the move.

---

## Finding 3 — the $50M volume leg is a large-cap filter wearing a gate's clothes

### The defect

`D_qullamaggie_ep` gates the 10% gap entry on `adv_dollar_20d >= $50M`. On the journal's 129
entry-reaction rows with a verified history:

| | count | of the book |
|---|---|---|
| gap ≥ 10% | 64 | 49.6% |
| …and `adv_dollar_20d >= $50M` | 26 | 20.2% |
| **dropped by the ADV leg alone** | **38** | **29.5%** |

The 38 dropped names have a **median market cap of $1.1B**; the book's 25th percentile is $385M.
The leg is a large-cap filter. As a **gate** it deletes a third of the population from the
artifact, and no reader can see that those names existed.

### The recommended change

Carry the same gap test over the `$5M ≤ adv_dollar_20d < $50M` band as a **separate branch**,
publishing `adv_dollar_20d` on every row, so the tiering — not an invisible floor — decides
what a reader sees. The large-cap branch stays untouched, so no published number changes there.

Both branches must map to the same stylist, so a name in both counts as **one** stylist, not two
— the same folding the volume-breakout screen already uses. A name in both tiers is a tiering
fact about one name, not two independent opinions.

**Status: LANDED (2026-11-30)** as **`D_qullamaggie_ep_smallmid`**, specified in
`references/filters.md` §D2. The large-cap branch `D_qullamaggie_ep` is untouched, so no
published number in the large-cap book moved. The two bands are disjoint by construction
(`>= $50M` and `>= $5M` with `< $50M`) and both fold into the `qullamaggie` bucket, so the
bucket count is still five and the Focus/Tier-A thresholds are unchanged. Live shibui,
`2026-11-27`: the new tier publishes **1 name** that the $50M floor was deleting.

---

## Finding 4 — the screens cover less than half as many overseas entries, and the dollar floor is not the reason

The suite runs on a US universe, so this was never measured. It is measurable, and the gap is
large.

**Re-measured against the landed definitions** (2026-11-30, eleven branches; the published
`operator-journal/` family was rebuilt on the same definitions):

| branch | status | international (n=1,006) | US (n=1,578) |
|---|---|---|---|
| `A_stockbee_4pct` | shipped | 343 (34.1%) | 967 (61.3%) |
| `B_stockbee_ep9m` | shipped | 53 (5.3%) | 418 (26.5%) |
| `C_qullamaggie_rs` | shipped | 27 (2.7%) | 310 (19.6%) |
| `E_qullamaggie_5d_gainers` | shipped | 7 (0.7%) | 99 (6.3%) |
| `D_qullamaggie_ep` | shipped | 3 (0.3%) | 95 (6.0%) |
| `U_stockbee_dep` | **landed** (Finding 2) | 104 (10.3%) | 376 (23.8%) |
| `D_qullamaggie_ep_smallmid` | **landed** (Finding 1b) | 13 (1.3%) | 100 (6.3%) |
| `K_stockbee_anticipation` | **re-specified** (Finding 1) | 1 (0.1%) | 2 (0.1%) |
| `G_peoplewish` | shipped | 16 (1.6%) | 326 (20.7%) |
| `V_peoplewish_shoryuken` | **landed** (Finding 5) | 3 (0.3%) | 25 (1.6%) |
| **any branch** | | **374 (37.2%)** | **1,107 (70.2%)** |

The headline is robust to the changes: only **13 international rows and 25 US rows** are matched by
one of the four changed branches and nothing else, so the gap is a property of the shipped suite,
not of the findings above. The US rate is **86.2%** without the `market_cap > $300M` gate the CTEs
carry — 254 US rows fall below it.

**`G_peoplewish` IS a price-history screen and belongs in the table.** The earlier version of this
finding excluded it on the belief that it reads shibui's ownership and IPO tables; it does not —
`references/filters.md` §G defines it as ADR% ≥ 5 and 20-day average dollar volume ≥ $50M, which a
price history expresses exactly. Including it moves the US rate from 68.1% to 70.2% and the
international rate from 37.1% to 37.2%; 20 US rows are matched by `G_peoplewish` and nothing else.

### Why — measured, not assumed

The obvious explanation is the dollar-volume floor, and it is real: the median international
entry carries **$718,373** of 20-day average dollar volume against **$35,690,769** for the
median US entry — **fifty times less liquid**. Only 5.8% of international entries clear the $50M
floor where 44.4% of US entries do.

But lowering the floor does not fix it:

| floor on the suite's dollar-volume leg | international hit rate | branch hits gained |
|---|---|---|
| as shipped | 37.2% (374) | — |
| $10M everywhere | 38.7% (389) | +15 |
| $2M everywhere | 43.6% (439) | +65 |
| $1M everywhere | 46.4% (467) | +93 |

Nine points, and still forty short of the US 86.2%. The rest is that the two populations are not
the same shape on the day:

Every row of that ladder comes from the SAME matcher that produces the published verdicts, with
the dollar-volume leg moved and nothing else changed. The earlier version of this table mixed two
matchers across its rows — the "as shipped" row came from the shipped matcher and the lowered rows
from an older one — so its rows were not comparable with each other.

| metric | international | US |
|---|---|---|
| day change % | 9.86 | 10.19 |
| volume / ADV30 | **3.53** | 1.93 |
| ADR% (20d) | 4.14 | 5.77 |
| RS 3m % | 18.13 | 26.14 |
| gap % | 1.29 | 2.11 |
| distance from SMA50 % | 15.23 | 18.89 |

A US entry in this journal is an **extended, volatile, liquid** stock breaking out: up 26% over
three months, 19% above its 50-day average, in a tape averaging a 5.8% daily range. The
international entry moved the same amount on the day, on nearly **twice the relative volume**,
from a **much less extended** prior move, in a **quieter** tape.

### The recommended change: none of the obvious ones

**Do not ship an international tier of the existing branches with a lowered dollar floor.** It
recovers at most twelve points and still lands thirty short, and it would put a
volatility-expecting branch on a market that is quieter than the one it was tuned on.

The international half needs its own screen with its own legs — more volume expansion against a
*lower* prior advance and a *tighter* ADR — which is a build, not a parameter. Two further
constraints bind it: shibui holds no market cap for the off-US venues, so the `market_cap >
$300M` gate has no meaning there; and the US branches are written against a US universe with US
dollar volume, so every size leg needs a currency decision, not just a threshold.

**Status: FINDING ONLY — no change proposed to the existing branches.**

---

## Method and caveats

- **Winners only.** No control group is joined. Every rate here is a description, not an edge
  measurement.
- **The journal is mostly a scan.** 72.1% of its rows are `watchlist_scan` rows with no setup
  label at all, and 4.2% are annual ranked-list snapshots with no entry date. A row type split
  separates them; the published view carries it.
- **International symbol resolution is strict.** A symbol was accepted only when the price
  provider's own exchange string matched the journal's venue. A looser first pass accepted 26
  tickers that resolved to entirely different instruments — one well-known ticker resolved to a
  large-cap US automaker on a US exchange — because a bare ticker string resolves to a US
  listing when the local one is absent. Every published international row carries a
  venue-verification flag.
- **Currency is handled per leg.** Ratios are currency-invariant and are evaluated in local
  currency; the price floor and the dollar-volume floors are USD constructs and are converted at
  the rate on the entry date. Applying a USD price floor to a local price admits or rejects a
  row on a unit mismatch rather than on its shape.
- **The verdicts are recomputable.** The window fields the branch definitions read are published
  with the view, so the matcher can be re-run against the published CSV alone: all 2,584
  enriched rows reproduce their own stored verdict, with no mismatches.
- **Madrid is a data-availability gap, not a market finding.** 40 of 43 Madrid tickers have no
  resolvable price history, so that venue enriches at 7.0% while every other major venue lands
  between 80% and 100%.
- **The coverage table in Finding 4 has been RE-MEASURED against the landed definitions**
  (2026-11-30, eleven branches) and the published `operator-journal/` family was rebuilt on the
  same definitions. The published verdicts reproduce their own stored values: all 2,584 enriched
  rows re-derive from the published window fields with **0 mismatches**. The re-measurement also
  corrected two things the earlier version of this finding got wrong: `G_peoplewish` IS a
  price-history screen and belongs in the table, and the dollar-floor ladder mixed two matchers
  across its rows.

## Where the data is

| what | where |
|---|---|
| the published view, the brief, the vocabulary, the column contract, the manifest | `karizaco/minimax-cloud-outputs` → `operator-journal/` |
| the publisher and its regression test | `karizaco/minimax-cloud-outputs` → `scripts/build_journal_view.py`, `scripts/test_journal_view.py` |
| the journal itself | **not published.** It is a private trading record; the free-text note column was emptied before publication and the removal is counted, not silent. |

---

## Finding 5 (landed ON THIS BRANCH) — the shoryuken screen, and the HTF definition that could not be a branch

*Appended 2026-11-30. This section extends the document above: the suite now
carries **eleven** sweep branches, not ten.*

Two more archetypes came out of the same journal read. One of them became a
live branch; the other did not, and the reason it did not is the more useful
half of this finding.

### The shoryuken screen — `V_peoplewish_shoryuken`, LANDED ON THIS BRANCH

The trading journal carries **24 shoryuken rows**, **17** of them US
(NYSE/NASDAQ/AMEX) with an exact date. No branch reached them. The structure
was read off the journal's own rows — the worked example is HIMS on
2025-05-01: a +23.03% impulse on 2025-04-29, a −5.54% tight red day on
2025-04-30 whose range (6.47%) is smaller than the impulse day's (14.24%), and
the buy filling over the tight day's high on 2025-05-01.

The five legs, at the calibrated thresholds:

| leg | rule | threshold |
|---|---|---|
| the impulse | the best 1- or 2-session advance ending at E-2, E-3 or E-4 | ≥ +10% |
| the red day | E-1's close against E-2's | ≤ −2% |
| the tight day | E-1's range strictly smaller than the impulse day's range | required |
| extended from the 10 | the impulse's closing price against the 10-session mean | ≥ +10% |
| holding a rising 5 or 10 | see below | either |

**One part of the definition is not a plain trailing mean.** The rising-10 test
is `sma10 > (sma10 * 10 - close - close_1d_ago) / 9` — it subtracts **two**
closes and divides by **nine**, and it is NOT the 10-session mean of the
previous session. Porting it as one is the single most likely way to get this
screen wrong, so the emitter writes it out longhand.

**Status: LANDED (2026-11-30)** as the branch **`V_peoplewish_shoryuken`**,
specified in `references/filters.md` §V. The letter is `V` because §A–§U are
taken and this suite ties a branch's id letter to its specification's section
letter. It sorts by `impulse_move_pct DESC` — the size of the impulse that
preceded the tight red day, which is what separates a good shoryuken from a
marginal one.

Measured on live shibui, `2026-11-27`:

| | names | detail |
|---|---|---|
| journal's own US shoryuken rows | 17 | 24 journal rows, 17 US with an exact date |
| **caught by the branch** | **6 of 17** | **ALTO, ARWR, GEOS, ONCY, KULR, QBTS** |
| live US universe | 10,398 | exchange-filtered, valid 20-session ADV |
| **published by the branch** | **38** | **0.37% of the universe** |

The 38: ABLV, ACIU, AKAN, AMCI, ARMP, ARVN, BDRX, BYSI, CD, CELU, CNF, DGZ,
DNTH, EDSA, ELOX, FUFU, GMM, IAM, IZM, KRRO, MBRX, MRNX, MSS, NERV, OCGN, ONEG,
PHOE, PLAG, POWW, PTHS, RMSG, RNAC, SOWG, UCL, VEEA, VIVS, WETO, YOUL. The
impulse sizes run from **11.63% to 285.1%**.

**The SQL and the Python predicate were compared name-for-name, not by count.**
The same predicate was written twice — once as the calibrated Python, once as
the shipped SQL — and both were run over the same 10,398-name universe: the
two name sets are **identical**, 38 for 38. The 17 journal rows were run
through the SQL the same way, and it catches the same **6**.

**This branch does not carry the house pre-filter, and that is measured.** The
pre-filter (`close > $3`, `market_cap > $300M`, `avg_volume_30d > 100k`) is
applied to every other sub-screen. Measured on 2026-11-27, it would leave:

| pre-filter leg | names left of the 38 |
|---|---|
| `market_cap > $300M` | **6** (ARVN, CD, DNTH, IAM, PHOE, POWW) |
| `close > $3` | **15** |
| `avg_volume_30d > 100k` | **17** |

Two of the 38 (DGZ, MRNX) have **no valuation row at all**, so a
`market_cap > $300M` join deletes them on the join rather than on the floor. A
shoryuken is a small-cap momentum setup and the journal's own winners include
KULR, QBTS, ONCY and GEOS; a floor that deletes 32 of the 38 names would
delete the setup it exists to find. `G_peoplewish` is **untouched** — it
applies the floor itself, exactly as before, and its published names did not
move (427 passing names on 2026-11-27, before and after).

### The stylist folding — one stylist, two screens

Every shoryuken row in the journal carries
`archetype_source = "peoplewish 'shoryuken'"`. The setup belongs to the
peoplewish stylist, so `V_peoplewish_shoryuken` **folds into the `peoplewish`
bucket** rather than becoming a sixth one. This is the same precedent as
`TV_volume_breakout` → `jeff_sun` and `D_qullamaggie_ep_smallmid` →
`qullamaggie`: one stylist's two screens must not masquerade as two independent
opinions, or a name hitting both would score 2 stylist hits instead of 1 — and
would reach the Focus threshold (≥ 2) on one stylist alone.

**The bucket count stays FIVE.** `references/tiering.md` still says "out of 5",
and `FOCUS_THRESHOLD_STYLISTS` (2) and `TIER_A_THRESHOLD_STYLISTS` (3) in
`scripts/screen.py` did not move.

### O'Neill's High Tight Flag — a definition, NOT a branch

**Status: REFERENCE DEFINITION LANDED (2026-11-30), NO BRANCH.** The rule is
recorded in `references/filters.md` §W: a ≥ 25% prior advance, a 25-day flag
that has not retraced more than **15%** from its high (nor 10% from its low),
a breakout on ≥ 1.4× 50-session average volume above the 50-session mean. The
flag window **excludes today** — a window that includes today's high can never
be broken out of.

It is not a branch because the canonical rule matches **nothing**:

| retrace ceiling | journal's 21 US HTF rows | live names on 2026-11-27 |
|---|---|---|
| **≤ 15% (canonical O'Neill)** | **0** | **0** |
| ≤ 20% | 1 | 1 |
| ≤ 25% | 1 | 2 |
| ≤ 30% | 2 | 3 |

Their flags retrace **17.9% to 82.3%** against O'Neill's 15% ceiling. A live
branch on the canonical definition would publish an **empty book every day** —
and an empty book is indistinguishable from a quiet tape, which is the exact
failure the suite's coverage assertion cannot see through. Publishing it would
also invite the reader to believe the suite screens for it.

So the definition ships, with the measured mismatch attached, where it is
reviewable: if the journal's HTF cohort is ever re-specified, the thresholds
in §W are where the change goes.

### Landed in

**On this branch, which is not on `main`.** Nothing in Finding 5 ships until
this branch is merged. The published journal family already measures the
shoryuken screen, so the two must land together: **14 rows (1 international,
13 US) match `V_peoplewish_shoryuken` and nothing else**, and the published US
coverage is 70.2% with the branch and 69.3% without it.

- `cloud-prompts/skills/stock-screener-suite/scripts/screen.py` — the branch, its
  sort key, its stylist mapping, and the peoplewish family's support CTEs
- `cloud-prompts/skills/stock-screener-suite/references/filters.md` — §V (the
  screen) and §W (the HTF reference definition)
- `cloud-prompts/skills/stock-screener-suite/references/tiering.md` — the folding
- `cloud-prompts/skills/stock-screener-suite/SKILL.md` — the branch list and the
  folding note
- `tools/sweep_pipeline.py` — the branch list the pipeline fetches, and its label

---

## 2026-11-30 (later) — Finding 4 re-measured against the landed definitions, and the published family rebuilt

**Status: LANDED (2026-11-30).** The `operator-journal/` family in
`karizaco/minimax-cloud-outputs` was rebuilt on the eleven shipped branches, and
this finding's table was re-measured on the same definitions.

| what | before | after |
|---|---|---|
| branches measured | 10 (coil + DEP + tier landed, `G_peoplewish` excluded, shoryuken absent) | **11** — all of them, `G_peoplewish` included |
| international hit rate | 373 / 1,006 = 37.1% | **374 / 1,006 = 37.2%** |
| US hit rate | 1,074 / 1,578 = 68.1% | **1,107 / 1,578 = 70.2%** |
| US rate without the $300M cap gate | 81.1% | **86.2%** (254 rows below the floor) |
| dollar-floor ladder | four rows from **two different matchers** | four rows from **one** matcher |
| verdicts re-derived from the published file | — | **2,584 / 2,584, 0 mismatches** |

Two corrections fell out of the re-measurement and are now fixed in both the
published brief and this document:

1. **`G_peoplewish` is a price-history screen.** `filters.md` §G defines it as
   ADR% ≥ 5 and 20-day average dollar volume ≥ $50M. The earlier claim that it
   reads ownership and IPO tables was wrong; excluding it understated the US
   coverage by 33 rows and hid 20 US rows that no other branch matches.
2. **The dollar-floor ladder mixed two matchers.** Its "as shipped" row came
   from the shipped matcher and its lowered rows from an older one, so the rows
   were not comparable with each other. Re-measured with one matcher, the
   ladder moves the international rate from 37.2% to 46.4% at a $1M floor and
   still lands forty points short of the US rate.

The published brief also now states, where the international column used to
imply otherwise, that **every branch's SQL is US-only**
(`exchange IN (NYSE, NASDAQ, AMEX)`): the international column is the branch
*shape* applied to an off-US entry, not a production claim.

One consequence for anyone reproducing the journal: the matcher must read the
**published** numbers, not the raw floats. A raw close and its 4-dp published
twin can straddle a `>` comparison — two rows did (`4.19` versus
`4.1900000572`) — so the window fields are rounded in place before the verdict
is computed, which is what makes the file reproduce its own verdicts.
