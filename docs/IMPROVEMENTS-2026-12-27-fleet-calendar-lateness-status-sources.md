# IMPROVEMENTS — 2026-12-27: the early close, late runs, one status, and which sources work

**Date:** 2026-12-27 · **Scope:** the whole fleet (run-time files) plus #08, #15, #26b, #92a/b ·
**Evidence window:** `karizaco/minimax-cloud-outputs` artifacts and commits 2026-11-23 → 2026-12-26 ·
**Companion change:** the outputs repo (`scripts/earnings_reaction_scanner.py`, the run ledger,
`.github/workflows/rebuild-derived.yml`, `scripts/check_artifacts.py`).

> **How this deploys — read before merging.** Everything in the first table below is fetched
> by the routines AT RUN TIME from `main`, so **merging this branch to `main` is the deploy**:
> the next fire of every routine picks it up with no `cron_update`. Nothing here changes a
> scheduler entry. The two schedule proposals at the end are written down, with their
> evidence, and are NOT applied — they need `cron_update`, which the session that wrote this
> did not have.

## What changed, and how it reaches the fleet

| File | What | Reaches the fleet by |
|---|---|---|
| `cloud-prompts/_shared/nyse-early-closes.txt` (new) | the 13:00 ET early-close sessions, 2025-2028, separate from the closure list so no old reader can mistake a half-day for a holiday | run-time fetch by `window_check.sh` |
| `cloud-prompts/_shared/slot-policy.json` (new) | per-slot policy keyed by the window check's `--name`: what an early close does to the slot (`skip` / `as_close` / `run`), when a run is labelled late, an optional stall limit | run-time fetch by `window_check.sh` |
| `cloud-prompts/_shared/window_check.sh` (`WINDOW_CHECK_V3`, keeps `WINDOW_CHECK_V2`) | gate 3: the early close; gate 4: an opt-in stall limit; prints `session-close:`, `session-mode:`, `run-status:`, `lag_min:` and `note:` lines the agent must follow; writes a state file for the run record; **fix:** `--holidays-file` was applied before the argument loop and silently ignored | run-time fetch (21 prompts), capability check unchanged |
| `cloud-prompts/_shared/push_artifact.sh` (2026-12-27.1) | commits a **run record** `runs/<YYYY-MM>/<date>__<NN>__<slot>.json` in the SAME commit as the artifact: scheduled fire, first/last push, stall, delivery lag, run status, early close, the scan-line state beside the front-matter status | self-heal (the script re-execs a newer `main` copy) |
| `cloud-prompts/_shared/PROMPT-BLOCKS.md` | four new fleet sections: RUN STATUS / EARLY CLOSES / LATENESS, the STATUS CONTRACT, SOURCE STATUS, ARTIFACT LAYOUT — each subordinate to a routine's own pinned gate | run-time fetch by every digest routine |
| `cloud-prompts/_shared/source-status.json` (new) | machine-readable status of 12 sources from the Cloud egress, each with its evidence | run-time fetch (PROMPT-BLOCKS ## SOURCE STATUS) |
| `cloud-prompts/_shared/preopen_capture.py` (`CAPTURE_STALE_CAUSE_V1`) | a declined capture names WHY the anchor is stale: holiday, weekend, a fire after the close, or unknown | run-time fetch by #92a/#92b (version pin unchanged, deliberately) |
| `skills/stock-screener-suite/scripts/premarket_pull.py` | #08's Nasdaq requests use the plain `Mozilla/5.0` UA | run-time fetch by #08 |
| `tools/check_premarket_refresh.py` | #26b's gate pins the four V3 labels as OPTIONAL front-matter keys | run-time fetch by #26b's gate |

## 1. The early close (2026-12-24) — evidence and fix

The session closed at 13:00 ET and the fleet did not know it:

| Routine | What it published | File |
|---|---|---|
| #04 (15:40) | "the candle is read at ~15:40 ET … the entry is today's 16:00 close" | `daily-screens/2026-12-24/reversal-bullish-3_55.md` |
| #10 (14:00) | an "intraday" breadth read, an hour after the close | `daily-screens/2026-12-24/breadth-snapshot.md` |
| #15c (16:05) | "the 16:00 bell", a "SETTLED 16:00 close" | `earnings/2026-12-24-reactions-bell.md` |
| #16 (16:35) | "US cash session close 16:00 ET" | `options-flow/2026-12-24.md` |
| #17 (15:50) | no pre-close board and **no marker** | `us-stocks-in-play/` |

`window_check.sh` now reads `nyse-early-closes.txt` and judges the early close against the
FIRE's clock, like every other gate. `slot-policy.json` says #04, #17-preclose, #04b and #17b
**skip** a fire at or after an early close (their whole point is the live session, or settling
a board that was skipped), #10 runs as a **settled-close** read, and every other slot **runs**
with the printed `session-close: 13:00 ET` line telling it what "the close" means.

**Tests:** `cloud-prompts/_shared/window_check_test.sh` — 32 cases, including the same 15:40
fire with `--on-early-close run` (it must publish: the gate is the POLICY, not the clock) and
the parity of the inline fallbacks with both calendar files. The parity case that compared the
holiday list with #90's prompt is replaced: #90 reads `nyse-holidays.txt` at run time since
`658d973`, so the old case found an empty list and had been FAILING on `main`.

## 2. Late runs — evidence and labelling

First delivery of each slot, December 2026 (commit time vs the slot, ET):

| Routine | Slot | Sessions | > 1 h late | > 4 h late | Median lag (min) |
|---|---|---|---|---|---|
| #26 pre-market brief | 08:30 | 18 | 5 | 1 | 19 |
| #26b refresh | 09:20 | 17 | 3 | 3 | 8 |
| #07 focus-rvol | 09:45 | 18 | 3 | 2 | 11 |
| #17 open board | 09:50 | 18 | 7 | 4 | — (logs: 12-17 39.5 h, 12-22 46.6 h) |
| #20 EOD CSV | 16:00 | 18 | **16** | 1 | **94** |
| #23 post-market | 22:30 | 18 | 2 | 1 | 13 |

Two different things are in that table. The multi-hour stalls cluster in the 08:30-09:50
window and carry the Token Plan error (`daily-briefs/2026-12-24-pre-market-refresh.md`:
"PUBLISHED LATE - 20:53 ET … Token Plan usage limit"). #20's lag is its OWN run time (the venue
sweep of ~4,800 symbols), not a stall — it is late every day by about the same amount.

**What shipped:** the window check labels a run `late` when its stall exceeds the slot's
`late_after_min` (15 by default), prints the lag, and tells the agent to write
`run_status: late` / `lag_min:` into the front matter and the scan line's caveat. The run
record carries it, so the outputs repo can show it without parsing prose.

**What did NOT ship — proposals that need `cron_update`:**

1. **Opt-in stall limits.** `slot-policy.json` supports `max_stall_min`; every slot is `null`
   (always publish, the fleet's current behaviour). Setting it to e.g. 240 for #07 and
   #17-open would SKIP a "09:50 open board" that would otherwise publish at 21:14 ET as a
   reconstruction — and would stop that reconstruction from spending quota late in the day.
   This is a product decision, so it is left to the operator: a one-line JSON change, no
   redeploy.
2. **Thin the 08:30-09:50 cluster.** Nine routines fire in 80 minutes (#26, #92a 08:30; #08
   08:34; #25 08:45; #26b 09:20; #07 09:45; #17, #92b 09:50; #12 10:00). Moving work out of the
   window only helps if it reduces what the window spends, so the proposal is to REMOVE
   duplicate work rather than shift it: four routines run their own pre-market gap pull (the
   brief's TradingView pull, #25's pull, #08's ladder, #92a's tape) with different gates (3% vs
   4%, $100M vs $200M) and publish different numbers for the same name (USAR -8.1 / -8.53 /
   -8.96 % on 2026-12-24). One shared pull — #92a's 08:30 tape is the natural owner, it is
   already published as `preopen-feed/<date>-0830.jsonl` — consumed by #26, #08 and #25 would
   cut three pulls and make the numbers agree. That is a change to three skills and their
   gates and is not attempted here without a test fire.

## 3. One status contract — evidence and fix

On 2026-12-23 most of the fleet described its own status two ways: every settled earnings
file of 2026-12-11..24 carried `**DEGRADED 1 · …**` over `- Status: \`ok\``, briefs carried
`status: ok` beside `degraded_sources: 2`. PROMPT-BLOCKS now states one vocabulary (`ok`,
`degraded`, `skipped`, `failed`), the count equality, that lateness is a SEPARATE axis
(`run_status`), and that a routine's pinned gate wins (#26b pins `status: ok`). The outputs
repo's scanner now writes `degraded` when it counted a degraded source, and the run record
flags any remaining disagreement as `status_consistent: false`.

## 4. Which sources work — evidence and fix

`source-status.json` records 12 sources. Three were costing the fleet a DEGRADED banner a day
for something that is not a degradation any more:

- **ntrt-backend** — `retired`: every `ntrt/2026-12-*.md` (17 of 17) ran Mode B because
  `GET /health -> HTTP 000`. Mode B is the routine's real primary.
- **xai-grok-live-search** — `retired`: HTTP 410 "Live search is deprecated"; the capture
  already runs without it.
- **nasdaq-api** — `ok` **with a client requirement**: the 2026-12-18..23 "unreachable" reports
  were the Chrome-like UA (`3e7ac4a`, `d26724f`). #08's `premarket_pull.py` still sent
  Chrome/122 to Nasdaq and recorded the tape origin as UNREACHABLE on every fire from 12-18 —
  0 of 12 Focus rows evidenced, 0 flagged on 7 of 9 sessions. It now sends the plain UA.
  **Unverified from here:** the session's own egress gets HTTP 403 from Nasdaq for both UAs,
  so the next #08 fire is the test.

A `retired` source is not counted in `degraded_sources`. That is the point: a banner that says
DEGRADED every day stops being read.

## 5. The false "market is closed" skip

`preopen-feed/2026-12-23-0950.SKIPPED.md` and `-12-24-0950.SKIPPED.md` said "the market is
closed" about two trading days; the checkpoints had been stalled and ran at 21:48 and 20:59 ET.
`stale_anchor_cause()` separates holiday / weekend / after-close / unknown and the marker now
names it. `market_closed: True` stays the machine flag (exit 3, the checker's token).
**Test:** `tools/test_preopen_capture_stale_cause.py` (8 cases, one of which proves the table
catches an always-"closed" implementation); `tools/test_preopen_capture_anchor.py` still 3/3.

## Tests run for this change

| Suite | Result |
|---|---|
| `cloud-prompts/_shared/window_check_test.sh` | 32 passed (was 16 passed / 1 failing on `main`) |
| `cloud-prompts/_shared/push_artifact_run_record_test.sh` (new, end-to-end against a local bare repo) | 15 passed; with the record disabled 12 fail, with the contradiction check removed 1 fails |
| `tools/test_preopen_capture_stale_cause.py` (new) | 8/8 |
| `tools/test_preopen_capture_anchor.py` | 3/3 |
| `tools/test_premarket_refresh_contract.py` | 31 mutations, 31 caught |
| `tools/test_premarket_contract.py`, `tools/test_premarket_pipeline.py` | OK |
| `tools/test_schedule_drift_contract.py` | 52/54 — the SAME two failures on `main` (pre-existing, not touched) |
