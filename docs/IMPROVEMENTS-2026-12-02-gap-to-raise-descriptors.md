# IMPROVEMENTS — 2026-12-02: the gap-to-raise descriptors across #08, #15, #15b, #17, #25, #26, #26b, #92b

- **Date:** 2026-12-02
- **Scope:** the six changes approved from the GTLB fade analysis (GitLab Q3 FY27, reported
  2026-12-01). Six routines now publish the analysis and the warning that was missing.
  **Nothing is filtered**: no name is dropped, de-ranked, de-tiered or skipped.
- **Evidence base:** GTLB's own 2026-12-02 tape plus its base rate — the 2026-09-01 print
  (pre-close $45.09 → open $55.20, +22.4%, **55% of the gap given back in the same session**,
  +4.57% six sessions later) and the 2026-06-03 print (−2.80% on the day, −10.40% by D+7).
- **Status:** implemented, tested. The suite is **48 passed / 4 failed** — identical to the
  pre-change baseline, and the four failures are pre-existing
  (`test_bonde_stop_rule.py`, `test_reaction_contract.py`,
  `test_reaction_earnings_tier.py`, `test_tv_scan_contract.py`).
- **One implementation, six call sites:** `cloud-prompts/_shared/gap_fundamentals.py`
  (marker `GAP_FUNDAMENTALS_V1`, selftest 33/33). Every engine loads it from disk with a
  local fallback, so a board is never missing the measure because a sibling import failed.

---

## 0. The finding

GTLB reported Q3 FY27 after the close on 2026-12-01: a beat **and** a raise.

| measure | value |
|---|---|
| FY27 revenue guide | midpoint $1,131M → $1,157M = **+2.30%** |
| FY27 EPS guide | $0.85–0.87 → $0.90–0.91 = **+5.23%** |
| pre-market high | $62.45 (**+31.3%**) at 04:05 ET; low $58.51 at 09:29 ET |
| the open | $55.81 (**+17.3%**) — and that was the day's high |
| 10:24 ET | $49.55 (+4.16%) → **~87% of the move handed back** |
| **gap ÷ guidance change** | 26.93 / 2.30 = **11.7x** (revenue), 5.1x (EPS) |
| EV / FY27 revenue | 5.84x at the $47.57 close → **7.98x** at the pre-market high (+37%) |
| margins | GAAP GM 83% vs 87%, non-GAAP GM 85% vs 89% (**−400bp each**) |
| operating income | non-GAAP **flat** ($43.4M vs $43.7M) on +20% revenue; GAAP loss −$41.1M vs −$12.4M |
| the beat itself | **$6.0M of the $11.6M was revenue-recognition timing** |
| FY27 guide | non-GAAP operating income $157M vs FY26 $162.8M; Q4 $34M vs $53.4M (margin 20.5% → 10.9%) |
| the tape | pre-market volume **819,315 on the Nasdaq tape vs 285,932 on TradingView** (6.88% vs 19.71% of 30d ADV) |

Four routines saw the same name that morning: #26 made it the cluster-C2 lead, #08 put it at
ladder row 1, #26b called it "one setup", #17 published it in Tier A with the verdict
`held`. **None of them could say that the gap was 11.7x the guidance change that caused
it, that the guide was a flat operating-income guide on a +20% revenue quarter, or that the
volume they were reading was a third of the real tape.**

The 09:50 board's own arithmetic was the tell: open +22.66% → +14.33% at 09:50 = **36.8% of
the gap already given back while the verdict still read `held`
(`HELD_RATIO = 0.50`; `faded` needs a price below $52.96).

## 1. The design rule: DESCRIPTORS, never filters

Every change below is **additive**. A new field is a DESCRIPTOR published **beside** a name.
No routine drops, filters, de-ranks or re-tiers a name because of a high ratio or a give-back.
The name is published either way; the reader decides.

Three rules the shared arithmetic obeys:

- **The ratio is DERIVED, never typed.** It is computed from two published numbers, so the
  table cell and the companion CSV can never disagree. The #26 checker asserts the agreement
  to within `max(0.15, expect × 0.02)`.
- **`n/a` is the honest value** when the guidance change is unknown. Never `0%` —
  a fabricated ratio is worse than no ratio.
- **A bare guidance RANGE is not a prior-and-new pair.** "`$1,156-1,158M`" is one number
  with a spread, not two numbers, and it must never be read as one. The #92b parser rejects a
  range over a ±40-char window and requires a guidance verb (price-target and analyst wording
  are excluded), and it stops backtracking across a capture.

Bands: `REFRAME_RATIO = 5.0` (a gap this many times the guidance change is a
**re-rating** of the story rather than a repricing of cash flows) and
`FADE_NOTICE_PCT = 25.0` (a give-back this large means the fade is in progress).

## 2. What each routine publishes now

| routine | the change | the field it publishes |
|---|---|---|
| **#26** 08:30 brief | the guidance DELTA in the catalyst cell + a ratio column | CSV `guidance_delta_pct` + a `Gap:raise` row in the C2 level table |
| **#26b** 09:20 refresh | the ratio in the gap-quality table, margin direction split out of `EARNINGS-RAISE` | a `Gap:raise` column + the driver class split |
| **#17** 09:50 in-play | a CONTINUOUS fade measure beside the binary verdict | `gap_given_back_pct` on every open-slot row |
| **#08** 08:34 gapper | the real pre-market volume (not TradingView's undercount) + the ratio | `avg_volume_30d` → `PM %ADV`, and `Gap:raise` in the ladder |
| **#25** 09:00 ntrt brief | the ratio + the margin direction | a `Gap:raise` column in the gap table |
| **#92b** 09:50 pre-open | the ratio + the margin direction | `Gap:raise` in the board's movers table |
| **#15** 08:00 reaction | a beat-quality descriptor | a `Move vs guidance change` column |
| **#15b** 12:15 settlement | a settled US gap path | a `THE US GAP PATH IS SETTLED HERE` section (a PATH, not a close) |

### #17 — the give-back beside the verdict

`gap_given_back_pct` is the percentage of the OPENING move already given back at the
decision time. It is published on every open-slot row, beside the verdict that still reads
`held` / `faded` / `reverse`. The verdict vocabulary and the tier rules
are **unchanged**: a name in Tier A with a material give-back is still Tier A. What changed is
that the reader can now see the fade arriving while the verdict still says the gap is held.

### #08 — the tape volume was a third of the real tape

The ladder read TradingView's `premarket_volume`: **285,932** for GTLB against the
Nasdaq tape's **819,315**. The absolute volume flattered a thin print and the share of the
name's own 30-day average (6.88% vs 19.71%) was computed off the wrong denominator. The pull
now also requests `average_volume_30d_calc` (the same scan, no extra request) and the
ladder publishes `PM %ADV` beside the volume.

## 3. The capability-marker chain

A shape change must move its marker: a cached OLD copy must never win and write the OLD shape.
Every marker below moved, and the checkers **grandfather** the older artifact version — they
apply the new clauses from the new version ONWARDS and never fail a historical board for a rule
that post-dates it.

| routine | what | before | after |
|---|---|---|---|
| #08 | the pull's capability marker | `premarket-pull-v2` | `premarket-pull-v3` |
| #08 | the renderer's capability marker | `premarket-render-v2` | `premarket-render-v3` |
| #08 | the artifact's contract | `premarket-artifact-v6` | `premarket-artifact-v7` |
| #26 | the brief's contract | `premarket-brief-artifact-v2` | `premarket-brief-artifact-v3` |
| #26b | the builder's capability marker | `premarket-refresh-build-v7` | `premarket-refresh-build-v8` |
| #26b | the gate's capability marker | `premarket-refresh-v4` | `premarket-refresh-v5` |
| #17 | the pull's capability marker | `OPEN_0950_PULL_V3` | `OPEN_0950_PULL_V4` |
| #17 | the board's contract | `in-play-artifact-v4` | `in-play-artifact-v5` |
| #92b | the capture's version | `2026-12-02.1` | `2026-12-02.2` |
| #92b | the renderer's capability marker | `PREOPEN_DIGEST_V2` | `PREOPEN_DIGEST_V3` |
| #92b | the gate's version | `2026-11-30.1` | `2026-12-02.1` |

**The grandfathering rule, per routine:**

- **#08** — a v6 artifact carries the v2 pull/render markers and is checked against the rules in
  force when it was written; the `PM %ADV` and `Gap:raise` ladder columns are
  required from v7 onwards. The marker-line check is version-gated, so a v6 board is not failed
  for carrying the older markers.
- **#26** — the CSV's `guidance_delta_pct` and the tables' `Gap:raise` column
  are required from v3 onwards; a v2 brief is checked without them. The marker check now also
  REPORTS which version the brief carries, because that is what decides the rule set.
- **#17** — `gap_given_back_pct` is a required CSV column from v5 onwards; a v1–v4 board
  is grandfathered against it. v4 joins the legacy set.
- **#26b / #92b** — the builder and the gate move together, so the board and the rules that
  check it are always the same vintage. A stale builder cannot win the fetch ladder.

**The rules now apply MONOTONE.** Each rule applies from the version that introduced it
onwards, so a marker bump can never silently DROP a rule from a board that was already carrying
it.

## 4. Three defects this work exposed

1. **The in-play checker's version handling was not monotone.** `contract_v2` was
   `got in ("in-play-artifact-v2", CONTRACT_VERSION)` — so a **v3** board was checked
   against NEITHER the v2 rules nor the current ones, while the comment said "v2 and v3". The
   bump surfaced it. The rules now run through `ver_at_least()`, and a v3 board is
   checked against the Tier B rules it was always owed.
2. **A board with NO contract marker crashed the checker.** `got` was only assigned
   inside the `else` branch of the marker check, and the 5-day-expectation clause read
   it one screen later — a `NameError` instead of a failed contract. `got` is
   now initialised, so a marker-less board fails C2 with a message and does not take the gate
   down.
3. **The #92b gate's cell reads were hard-coded column indices.** Adding one column to the
   digest table silently moved the `Conf` and `When it broke` reads. Every cell
   read in that gate — and in the digest contract test — is now **BY NAME**, so the next column
   cannot check the wrong cell.

## 5. What was deliberately NOT changed

- **The momentum gate.** The 4% / 50,000-share / 25-share bar is unchanged. It behaved
  correctly: GTLB never entered the Focus book, and the Focus book published zero flags that
  morning. A gate that was right is not a gate to tune.
- **The #17 tiers and the verdict vocabulary.** Unchanged. "held" plus a material give-back is
  still Tier A with the verdict `held`; the give-back is published beside it.
- **The #26b setup-slot ladder.** Unchanged. The original triage design — a new rung that
  EXCLUDED names above a ratio — was **rejected**: it would have hidden exactly the names this
  work exists to explain. It became an additive column plus a `RE-RATING` marker.
- **#08's gap threshold.** Unchanged.
- **No name is dropped, de-ranked, de-tiered or excluded anywhere in this change.**

## 6. The test evidence

| suite | before | after |
|---|---|---|
| the whole repo (`for t in tools/test_*.py`) | 48 passed / 4 failed | **48 passed / 4 failed** (the same four) |
| `gap_fundamentals.py selftest` | — | 33/33 |
| `preopen_feed.py selftest` | — | 4 verdict cases + 8 give-back checks |
| `test_premarket_contract.py` | — | 30/30 breaches caught |
| `test_premarket_brief_contract.py` | — | 30/30 breaches caught |
| `test_premarket_refresh_contract.py` | — | 188/188 contract checks |
| `test_in_play_contract.py` | — | 30/30 breaches caught |
| `test_preopen_checkpoint_contract.py` | — | 78/78 cases |
| `test_preopen_digest_contract.py` | — | PASS |

Every new gate is proven to bite by its own fault-injection test — the column missing, the
ratio disagreeing with the CSV, the give-back column dropped from the CSV.

## 7. Deployment notes

- **#26's marker moves in the repo's prompt and spec.** The deployed cron #26 prompt must be
  re-synced before the v3 clauses bind (the prompt-sync loop is SHA-256 driven). The window is
  **safe**: a brief published under the old prompt carries v2 and is GRANDFATHERED — it passes,
  without the new descriptors, rather than failing the run.
- **#15 / #15b: the pipelines live in `karizaco/minimax-cloud-outputs`, not here.** The
  change is at the SKILL-contract level in this repo. The pipeline must emit
  `Move vs guidance change` and bump `REACTION_ARTIFACT_V2` → `V3` in
  the outputs repo. **The marker was deliberately NOT bumped here**: the cron prompt's fetch
  ladder demands `REACTION_ARTIFACT_V2` from the fetched pipeline, so bumping this
  repo's copy first would break the fetch. The order is pipeline first, then this repo.
- **#15b publishes a PATH, not a close.** The settlement slot's "no US rows" rule holds (the
  US session is open at 12:15 ET), so the settled US gap path is published as a path with the
  bell recomputed at 16:00 — not as a close that does not exist yet.

---

## 8. The second deployment: the #15/#15b column, in the outputs repo

The change above was made at the SKILL-contract level, because the #15/#15b **pipelines live in
`karizaco/minimax-cloud-outputs`**, not in this repo. That is now done.

- **`scripts/earnings_reaction_scanner.py`** (`SCRIPT_VERSION 2026-12-01.1 -> 2026-12-02.1`) publishes
  **`Move vs guidance change`** beside every published row, in six tables: the EU/UK settled
  table and the US, US QUIET, EU/UK, ASX and APAC/Gulf headline tables.
- **Where the number comes from.** The agent read the issuer's release, so the CATALYST cell
  names the PRIOR and the NEW guide when the name was moved by a guidance change (e.g.
  `FY27 revenue guidance raised to $1,156-1,158M from $1,129-1,133M`); the pipeline derives
  the % change and the ratio from that pair. The arithmetic is the SAME shared helper
  (`gap_fundamentals.py`), loaded from disk with an identical local fallback - the pipeline is
  fetched STANDALONE, so the measure must never be missing from a board.
- **The honest values.** The denominator is NAMED (`11.7x revenue`) - a revenue raise and an
  EPS raise are not the same number. `n/a` means the guidance change was not sourced, never
  `0%`. A price target is not a guidance change, and a pair whose two sides carry different
  units is not comparable; both publish `n/a`. The connector decides the order:
  `from A to B` and `A -> B` give (prior, new); `raised to B from A` gives (new, prior).
- **`ARTIFACT_CONTRACT` moves `REACTION_ARTIFACT_V2 -> REACTION_ARTIFACT_V3`.** The legacy
  marker STAYS in the pipeline file, so the deployed fetch ladder - which greps for it - keeps
  matching and no leg fails closed in the window.
- **The checker** (`tools/check_reaction_artifact.py`) accepts V3, **GRANDFATHERs** a V2 artifact
  (the v3 clauses apply from v3 ONWARDS), and requires the new column only on a V3 artifact.
- **`CHECKER_VERSION` is deliberately UNCHANGED** at `reaction-checker-2026-11-20.1`. Both #15 and #15b
  pin that exact string in their fetch ladder as a FLOOR, so bumping it would fail BOTH legs closed
  until both prompts were re-deployed in one deliberate step. The floor still rejects a stale
  pre-fix copy - which would reject a conforming artifact rather than wave it through - so the safe
  direction is preserved. **The marker moves with the NEXT contract change, and both prompts are
  re-deployed in that same step.**
- A cosmetic defect fixed on the way: the AU table's separator row was one cell short of its
  header. It is now derived from the header, so a column can never be added to one and not the
  other.
- **Tests:** the outputs repo's own suite grew to **51 tests, all passing** (six new cases pin the
  pair, the derived delta and ratio, the price-target refusal, the mixed-unit refusal and the EPS
  denominator). The migration repo's `tools/test_reaction_contract.py` is unchanged at
  **36 passed / 1 failed** - the one failure is the pre-existing environmental
  `the scanner file could not be found`.

### The prompt re-deploys that DID happen (2026-12-02)

The gap-to-raise change touched two deployed prompt files, so both were re-deployed byte-exactly
with the harness (`tools/deploy_prompts.py --emit` + `cron_update`, schedule and timezone
always resent, `enabled` never sent):

| routine | task | bytes | verified |
|---|---|---|---|
| **#26** | 457175063601252 | 22096 | sha256 `bc03d8c537f6727d` - matches the repo file; the thinking variant survived |
| **#15b** | 462188555329817 | 13471 | sha256 `f4ad8003de107df1` - matches the repo file |

The fleet-wide drift check then read **27 routines byte-identical to the repo** (exit 0).

**The #26 sequencing hazard, and why it did not bite.** The deployed #26 prompt greps the fetched
checker for `premarket-brief-artifact-v2`. After the merge the checker carries v3 - and it
still CONTAINS the v2 string, in `LEGACY_CONTRACT_VERSIONS`, so the old ladder's grep still
matches. Without that the deployed prompt would have failed closed and published NOTHING.
