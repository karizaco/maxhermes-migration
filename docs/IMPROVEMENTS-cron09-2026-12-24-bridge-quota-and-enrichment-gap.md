# Cron #09 — 2026-12-24: the bridge quota is per-PACK, and the enrichment pass silently drops 80 symbols

Two findings from the 2026-12-24 18:30 ET fire of cron #09 (stock-screener-daily-sweep-18:30).
Neither changed the artifact's published numbers; both are recorded here because the first one
kills a run and the second one quietly ships a half-populated CSV.

---

## 1. The pipeworx BYO tier is per-PACK, not per-bridge — `market-recap` died while `shibui` lived

**What happened.** Phase 1 of the sweep completed every stage and then died on the LAST
stage, the book quotes:

```
[sweep-pipeline] collecting the book quotes (bridge market-recap) ...
PipelineError: bridge call failed (market-recap/get_quotes):
{"error": "tool_error", "detail": [{"text": "{\"error\":\"rate_limit_exceeded\",
 \"message\":\"Daily limit reached for the BYO key tier (200 tool calls/day).
 Add credits or start a plan ...\"}"}]}
```

The message names the **BYO key tier, 200 tool calls/day**. That tier is **fleet-shared** —
every routine that spends `market-recap` calls spends the same budget, and it was already
exhausted when this fire reached its last stage. The pipeline fails closed, so without a
recovery path the run would have published nothing.

**The asymmetry that matters — and the trap in reading it.**

The obvious reading of "the bridge is rate-limited" is "the bridge is unavailable", and the
correct response would be to abandon the run. **That reading is wrong.** The quota is a
pipeworx **pack** quota, and the bridge hosts packs with **separate** budgets:

| pack | host | quota | state at 18:30 ET on 2026-12-24 |
|---|---|---|---|
| `market-recap` | `gateway.pipeworx.io` | pipeworx BYO tier, 200 calls/day, FLEET-SHARED | **exhausted** |
| `shibui` | `mcp.shibui.finance` | separate | **still answering** |

Verified directly, minutes after the failure:

```bash
python3 /workspace/mcp_bridge.py shibui stock_data_query args.json
# [{"latest_date":"2026-12-23"}]      <- shibui, fine
```

and a supplementary shibui enrichment call for 80 symbols also succeeded in the same window.

**So the recovery is NOT "the run is dead".** The recovery is: finish the run on the packs
that still answer, and re-source the ONE stage that died from the ladder rung below it.

**What the recovery looked like (and it cost zero further metered calls).**

1. **The quotes stage** was re-sourced to the **Nasdaq public quote API** over urllib with a
   plain `Mozilla/5.0` UA (`api.nasdaq.com/api/quote/{SYM}/info?assetclass=stocks`) — the
   rung PROMPT-BLOCKS' source ladder names, and the one the memory topic
   `market-data-access-paths` records as reachable from this egress. All 19 book names came
   back with `marketStatus: Closed`. Cross-checked against the TradingView settled close:
   **19/19 agreed, max divergence 0.31%**, and every difference was a penny (e.g. ALM 9.36
   vs 9.35, BRUN 4.945 vs 4.96). The artifact names the real source of record in its front
   matter and in `same-day-prints.md` — it does NOT claim the bridge served the close.
2. **Nothing was re-fetched.** The collectors were patched **in memory** (the pipeline file
   on disk was never modified) so the re-render replayed the persisted phase-1 outputs. This
   is the pattern `tools/sweep_two_pass.py` already establishes, and it is why the rerun
   spent no bridge quota at all.
3. The volatility pair was unaffected in the end: the Cboe CDN is 403 from this egress (a
   standing block, first seen 2026-11-19), and the Yahoo chart-API fallback served the pair
   from one session bar.

**The VIX pair was independently corroborated** — worth recording because the fallback
carries a fallback label and the number should not have to be taken on trust. CBOE's own
`daily_prices/VIX3M_History.csv` settles 2026-12-24 at **18.71**, matching the published
VIX3M exactly, and CBOE's VIX history carries the **15.68** prior close. Two independent
facts from the source of record's own history file.

**Recommendation.** Two changes to the fleet's shared material:

- The `PROMPT-BLOCKS.md` source ladder should say the pipeworx BYO tier is a **pack** quota.
  A routine that reads "the bridge is rate-limited" and stops has mis-read a pack failure as
  a bridge failure. The shibui pack must be probed **separately** before the run is abandoned.
- `tools/sweep_pipeline.py` should treat a `rate_limit_exceeded` on `market-recap` as a
  **degradable source**, not a fatal error: re-source the quotes stage from the Nasdaq rung
  and publish `degraded_sources: 1` for it. Today that fallback lives in no shared script,
  and the run only survived because this fire carried a local driver.

---

## 2. The merged enrichment pass silently dropped 80 of 781 symbols — and prior runs shipped it

**What was found.** After the re-render, `master.csv` carried **80 rows whose
`already_moved_pct`, `adr_pct_20d`, `close_<T+1>` and `chg_pct_<T+1>` cells were EMPTY**,
and `_results.json` carried the same 80 candidates with no screen-session close at all.

**The names identify the cause.** All 80 blanks were `jeff_sun_canslim` (75) plus
`TV_volume_breakout` (5) origins. **Zero** of them were in the theme branch, and **zero** of
them were in the enrichment output at all — while the enrichment covered 701 other symbols.
So this is not a null-value rendering artefact: the symbols were **never in the query**.

**Why the merged enrichment missed them.** `collect_enrichment()` chunks ONE symbol list
(`ENRICH_CHUNK` at a time) and returns `WHERE h.rn = 1` from a `shibui.stock_quotes` window
filtered on `q.exchange IN ('NYSE','NASDAQ','AMEX')`. The CANSLIM names are **growth-screen
names on the FRESH/T+1 book that the sweep's own symbol list never assembled** — the
enrichment list was built from the sweep book's symbols and the theme pool, and the CANSLIM
branch's names fell outside it.

**This is NOT new.** The same blank pattern is in the **published** prior runs:

| run | rows | blank `close_<cron-day>` | blank `already_moved_pct` / `adr_pct_20d` |
|---|---|---|---|
| 2026-12-22 (published) | 710 | 62 | 107 |
| 2026-12-23 (published) | 754 | 92 | 109 |
| 2026-12-23 (local rerun) | 754 | 92 | 109 |
| **2026-12-24 before the fix** | 707 | 112 | **80** |
| **2026-12-24 after the fix** | 707 | 112 | **1** |

The **112** blanks in the `close_<cron-day>` column are a DIFFERENT and benign population:
names outside the TradingView universe that the fresh book scans (all `V_peoplewish_shoryuken`
origins, none present in `tv_sweep.json`). That is a universe difference, not a lost fetch.
The **~109 blanks in the T+1 screen-session columns** are the real defect.

**The fix, and it is cheap.** The shibui pack was **not** quota-blocked, so a supplementary
call for exactly the missing symbols closed 79 of the 80 (FBYDP is a preferred that clears
the exchange filter on its own terms and is legitimately absent):

```sql
-- the pipeline's own enrichment SQL, run for the symbols the first pass missed
WITH hist AS ( ... same shape as collect_enrichment ... )
SELECT h.ticker AS symbol, ROUND(h.adr_pct_20d::NUMERIC, 2) AS adr_pct_20d,
       h.close_t1, h.close_prev, g.gics_sector, g.gics_industry_group, g.gics_industry
FROM hist h LEFT JOIN g ON g.ticker = h.ticker
WHERE h.rn = 1
```

After the top-up the book's screen-session close column was populated for **706 of 707**
rows (1 blank: `FBYDP`), and the artifact's own stat moved from **117 of 627** to
**118 of 706** names already up more than 4% — i.e. **the published "already moved" statistic
was computed over 627 names when the book has 707.** The median (+0.96%) and mean (+1.17%)
shifted with it.

**Why this matters beyond the missing cells.** The "already moved" split is the single
number the artifact uses to separate the setup cohort from the momentum cohort, and the
suite's own audit measured that the momentum cohort is the one that gives the move back
(setup +3.25% at T+5 vs momentum -3.28%). A statistic computed over 89% of the book is
still a statistic — but it is a statistic about a **population the reader cannot see**, and
the artifact's sentence "`origin_class` and `already_moved_pct` are published on every row"
was false on 80 rows.

**Recommendations.**

- `collect_enrichment()` should build its symbol list from the **union of every branch's
  rows** — including the CANSLIM branch — not from the sweep book plus the theme pool. The
  skill's own §4.5.5a already warns about exactly this shape ("the enrichment must cover the
  UNION of the sweep book's symbols AND the theme branch's pool"); the CANSLIM branch is a
  third pool and it was missed.
- The pipeline should **assert** enrichment coverage the way it asserts branch coverage:
  `enrichment symbols == candidates` (modulo symbols with no equity quote), and fail the run
  on a shortfall instead of publishing a CSV with blank cells.
- The checker's ADR clause should cover the **T+1 screen-session columns** too, not only
  `adr_pct_20d` on the rows it already looks at. A blank-cell check on `close_<t1_date>`
  would have caught this on 2026-11-19.

---

## 3. Two smaller notes on the same fire

**A commit subject that breaks attribution.** The first push of this fire used
`--msg "cron (#09) 2026-12-24 ..."`. The fleet's triage greps for `cron (#)?NN ` — i.e.
`cron 09 ` or `cron #09 ` — and **`cron (#09) ` matches neither**, because the parentheses
break both alternatives. The artifact was on `origin/main` and `DELIVERY: ok` for every
path, but `verify_delivery.sh --nn 09` returned exit 4 (SUBJECT FAILED) for every path the
subject did not match. The fix is forward-only: push again with the script's **derived**
subject (`cron 09 stock-screener-daily-sweep-18:30 2026-12-24`) and the paths whose content
changed are re-attributed. **`push_artifact.sh` already derives the right subject — do not
pass `--msg` at all.** The paths that were not re-committed keep the older subject, so a
routine that pushes in more than one pass should let the script derive it on every pass.

**The scan line belongs in the artifact.** The house DELIVERY rule requires the scan line as
the first line of the narrative artifact after its H1. The pipeline renders `daily-sweep.md`
and `breadth.md` with an empty slot there and the check does not look for it, so the 2026-12-23
artifact carried the line and today's did not until it was inserted. `tools/sweep_pipeline.py`
should render the scan line itself (it knows `degraded_sources` and the subject), rather than
leaving it to the Agent to remember.

**A superlative that was not supported.** The first draft of this run's TL;DR called today's
896-advancer session "the strongest in the visible series". Checked against the published
cron #09 series it is not: 2026-11-23 published 755 advancing against 131 declining
(ratio 5.76) against today's 896/178 (5.03), and 2026-12-17 published 862/209 (4.12). The
claim was cut. **The A/D ratio is the number to compare across runs, not the advancing
count** — a bigger universe produces more advancers mechanically.