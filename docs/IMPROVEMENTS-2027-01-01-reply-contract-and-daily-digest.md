# 2027-01-01 — the reply contract is now enforced, and cron #93 condenses the day

Two changes went live on 2027-01-01, both of them run-time (a shared file edit, no prompt
re-paste): **the chat reply is now checked by a script instead of by good intentions**, and
**there is now ONE end-of-day thread to read** instead of twenty-nine.

---

## 1. What was wrong (measured on 2026-12-30/31, 43 delivered replies)

| Finding | Evidence |
|---|---|
| The mandated scan line was missing from **11 of 20** standard-format replies | the reply opened with "Run complete and verified end-to-end…", "All checks green…", "Settlement correction published and verified." |
| **4 replies were not replies at all** — raw model tool-call XML (`<invoke name="todowrite">…`, `]<]minimax[>`) delivered as the chat message | #10 and #23 on 2026-12-31; #17b and #05 on 2026-12-30 |
| **Cron #23's post-market brief for 2026-12-31 was never published** | the session died at turn 9 emitting that XML; `daily-briefs/2026-12-31-post-market.md` is absent from `origin/main` |
| Replies averaged **3,713 characters** (max 7,169) and repeated the artifact | the same numbers appear in the reply, the artifact, `derived/today.md` and the run record |
| **The artifacts were already correct** | 9 of 9 artifacts checked carry the scan line as the first line after the H1 — the generator writes it, the reply just did not repeat it |
| The rule itself was fine: it is in the shared `PROMPT-BLOCKS.md` §DELIVERY, and the four routines that failed it (15b/15c/17b/26b) explicitly defer to the shared block — **this was non-compliance, not a scope question** | the live prompts were checked one by one |

**Why it never showed up:** every routine has a CONTRACT CHECKER for its **artifact**. Nothing
checked the **reply**. The artifact was fine; the message a human reads was not.

## 2. What changed

### `cloud-prompts/_shared/check_reply.py` (new)

A stdlib-only script (no network, no model call, ~1 ms) that runs after the push and before the
reply is sent. It rewrites the reply in place and prints `OK` / `REPAIRED: …` / `FAILED: …`.

It enforces: no tool-call XML; the first line IS the artifact's own scan line; no narrated
preamble; the four required sections; `errors: n` equals the artifact's `degraded_sources: n`;
at most 8 bullets per section; a 3,000-character ceiling with the detail left in the artifact.
The machine-read routines (#01, #07, #90, #91, #92a, #92b, archive-flip-monitor) pass
`--exception` and keep their own shape — only the XML check applies to them.

On failure it does **not** ask the model to try again: it rebuilds a compliant reply from the
artifact's front matter + its summary block, and logs the original to
`refs/reply-rejects/{date}.jsonl`.

Tested against all 43 delivered replies of 2026-12-30/31: 31 repaired, 9 already compliant,
3 unrecoverable without an artifact (the XML leaks). Every repair is content-preserving — the
scan line comes from the artifact, the bullets are capped rather than cut, the tail is replaced by
a pointer.

### `cloud-prompts/_shared/PROMPT-BLOCKS.md`

- the shared helper fetch now pulls `check_reply.py` with the others;
- the scan line section: **copy it, do not re-type it** (the artifact already rendered it), and
  **nothing comes before it**;
- a new **item 6**: write the reply to `/workspace/_reply.md`, run `check_reply.py`, post the file
  as the script left it;
- a length target: **~1,200–1,800 characters** for the chat reply, detail in the artifact.

Both are run-time edits: the next fire of every routine picks them up with **no `cron_update` and
no re-paste**.

### `cloud-prompts/cron-prompts/93-daily-desk-digest.md` (new routine, 23:20 ET Mon-Fri)

One end-of-day thread. It reads `derived/{date}/today.md` and `derived/{date}/exceptions.md` —
the board the `rebuild-derived` Action publishes at 23:00 ET, twenty minutes before — and condenses
it into `daily-digest/{date}.md` and one chat message. It publishes no market data, computes no
numbers and changes no other routine's artifact. If the board is missing or stale it says so and
falls back to the day's own artifact scan lines.

It is registered in **every roster copy** — `tools/schedule-ground-truth.json` (routines +
spec_contracts), `tools/deploy_prompts.py`, `tools/gen_roster.py`, the auditor's STEP 4 table, the
`routine|path|tolerance` list and `NOT_YET_FIRED`, plus the generated `ROSTER.md` / `roster.json` /
`README.md` — so cron #91 sees 32 live / 32 expected and reports no drift.

## 3. The finding that matters more than the reply format

The expensive routines are not expensive because the model thinks hard. **They are expensive
because they patch the pipeline script while they run.**

Routine #16's 100 turns were, in order: read the improvement notes, `git log` the shared script,
clone the repo, then **rewrite `relvol_screen.py` with python string replacements**, hit a syntax
error, rewrite it again, and finally copy the patched file into `/workspace` and run it. The
routine was doing repository engineering at 16:35 ET.

Measured across nine sessions on 2026-12-31 (tool calls classified by intent):

| Routine | calls | patch code | repo archaeology | execute | fetch | memory |
|---|---|---|---|---|---|---|
| 16 options flow | 195 | 17 | 18 | 108 | 10 | 0 |
| 26 pre-market brief | 231 | 34 | 5 | 108 | 42 | 21 |
| 08 gapper | 208 | 0 | 16 | 80 | 36 | 0 |
| 25 NTRT gap | 210 | 5 | 4 | 95 | 40 | 1 |
| 26b refresh | 266 | 0 | 0 | 14 | 26 | 2 |
| 20 EOD watchlist | 197 | 0 | 19 | 13 | 2 | **85** |
| 09 sweep | 135 | 0 | 22 | 47 | 4 | 0 |
| **07 focus RVOL** | 42 | 0 | 0 | 14 | 6 | 1 |
| **92b pre-open tape** | 55 | 0 | 0 | 16 | 10 | 9 |

Two patterns:

1. **The two cheapest routines in the fleet (#07: 21 turns / 1.4M tokens; #92b: 25 turns / 2.3M)
   are the two whose procedure is ALREADY implemented as a working script.** They run it, read one
   summary line, and reply. The expensive ones do the implementation *during* the fire.
2. **Routine #20 spent 85 of its 197 tool calls (43%) editing the fleet's own memory topics** —
   31 reads of a 62 KB topic (1.9 MB pulled into its context) and 52 `memory_topic_edit` calls
   rewriting `cron-delivery-mechanics` mid-run. That is memory housekeeping, which
   `PROMPT-BLOCKS.md` explicitly forbids in a data routine ("Do NOT write findings into agent
   memory", "Do NOT append a dated section"). Fleet-wide on 2026-12-31: 186 memory calls and
   ~4.7 MB of topic text entering contexts.

**This is NOT an MCP limitation.** The cloud runtime does not register the `mcp__*` tools, so the
fleet goes through `mcp_bridge.py` or straight to the public HTTP endpoints the MCP servers wrap
(TradingView, shibui, StockTwits) — and the cheap and expensive routines use exactly the same data
path (`focus_rvol_run.py` and `preopen_capture.py` call those endpoints directly). The
difference is whether the procedure is finished code or a procedure for a model to carry out.

**Therefore the lever is not "rewrite the routine as a one-liner" — it is "finish the script in
version control".** The work #16 did at run time belongs in `relvol_screen.py`, in git, tested.
The memory housekeeping #20 did belongs in a weekly ops routine, not in a 16:00 ET data routine.

## 4. Cost model, for the record

`cache_read` is 95–99% of every session measured, including the cheapest — **that is normal** for
an agent loop (the context is re-sent every turn and served from cache) and is not a defect.
The quantity that matters is **turns × context per turn**:

| | #16 | #07 | ratio |
|---|---|---|---|
| turns | 100 | 21 | 4.8× |
| context/turn | 461k | 65k | 7.1× |
| tokens | 46.3M | 1.4M | **33×** |

2026-12-31 total: 328M tokens, 1,580 assistant turns, 3,458 tool calls, 95 artifact files.
Pre-open 06:30–10:00 = 52% of the spend; close 14:00–17:30 = 40%.

## 5. Not done, and why

- **The reply target (1,200–1,800 chars) is a prompt-level instruction**; `check_reply.py` only
  enforces the 3,000-char ceiling and the 8-bullet cap. If the replies stay long, the next step is
  to lower the script's ceiling — but that would start deleting content, so it needs a week of
  evidence first.
- **Cron #26b's artifact has no scan line** (`daily-briefs/{date}-pre-market-refresh.md`), so its
  reply cannot copy one. The script reports it rather than inventing a status. The artifact
  contract for that routine needs the scan line added.
- **The conversation titles still carry no clock time** (`[31-12] 26-agentic-pre-market-brief`).
  That needs the title block edited in all 31 prompts and re-deployed — 31 `cron_update` calls,
  each a chance to introduce byte drift. Worth doing as its own batch, with SHA-256 verification
  per routine, and only if the conversation list still reads badly.
- **The pack idea (one conversation per phase) was not adopted**: it needs script-first, and the
  shared pull layer (prior close / ADV / cap / catalyst text) must be separated from the live tape
  (price / volume / gap) before a 08:30 snapshot can feed a 09:50 board.
---

## 6. Second batch (same day) — the clock in the title, and #26b's scan line

**The conversation title now carries the fire time:** `[<DD-MM>] HH:MM · <NN>-<routine name>`
(e.g. `[31-12] 08:30 · 26-agentic-pre-market-brief`). The date stays first — the scan
convention, and the auditor's "did this fire ever start?" signal still works because the
platform's fallback title is still `[cron] <file>.md` — and the time next, so the conversation
list sorts by the clock instead of by routine number.

- 31 prompts edited (the time written literally into each, so the model never converts a cron
expression; #17 carries both slot times 09:50 / 15:50; #25, which follows the shared block,
gets its own 08:45), plus the shared `PROMPT-BLOCKS.md` CONVERSATION TITLE block and the
auditor's procedure line.
- all 31 re-deployed with `cron_update` and SHA-256-verified byte-identical to the repo;
`schedule_drift=0`, `prompt drift: 0`, `spec_findings=0`.

**#26b's refresh artifact now has the scan line** (it was the one artifact in the fleet without
one, so its reply could not copy it and `check_reply.py` had nothing to compare against):

- `tools/premarket_refresh_build.py` v10 publishes `degraded_sources` in the front matter — a
platform stall over 5 min, a missing 08:30 baseline, a truncated band, a branch that disagrees
with the gate — `status: ok|degraded`, and the scan line as the first line after the H1.
- `tools/check_premarket_refresh.py` v6 requires the scan line, its agreement with the front
matter, and exactly two separators. The golden fixture gained 4 mutations; 35/35 caught, and
the builder suite is 51/51.
- `premarket-refresh.md`: the pinned skeleton carries the H1 (it had omitted it), the
`degraded_sources` key and the scan line; the fetch markers bump to checker v6 / builder v10;
the reply rule `errors: n == degraded_sources: n`.

**Open defect found while testing the no-baseline path:** with the 08:30 baseline absent, the
builder can emit a setup whose Driver is not an anchored class, and the checker's
`BL-L1-ANCHORED` rule then rejects the artifact (`checker rc=1`), so a no-baseline run cannot
push. The builder and the checker disagree about rung 2 on that path. Pre-existing (it predates
the scan-line work) and not fixed here.

---

## 7. Third batch (same day) — the eight further ideas

| # | idea | state |
|---|---|---|
| 1 | weekly cost board | **done** — cron #94, Monday 06:00 ET, first fire 2027-01-04 |
| 2 | generate the reply from the artifact | **done** — `check_reply.py` builds it when the composed one is unusable |
| 3 | source-health roll-up | **done** — `derived/source-health.{md,csv,json}`, a builder + 5 tests |
| 4 | replay/smoke harness | not built |
| 5 | rescue path for a dead fire | not built |
| 6 | a fresher `derived/` board | **done differently** — the board now states what it COVERS |
| 7 | the CONVERSATION TITLE block into the shared file | not built |
| 8 | reply-repair telemetry | **done** — the repair is visible in the reply, and #94 counts it |

**#94 weekly-cost-board** (task `480246127968484`, Monday 06:00 ET, project 14002): per routine, the
runs, the assistant turns, the tool calls, the tokens, the median reply length and how many of its
replies the reply checker had to repair. Nothing in the fleet measured cost before: the run record
carries twenty keys and none of them is tokens or turns. The window check runs with `--holidays ""`
on purpose — the board is about a week that is already over, so a Monday market holiday must not
skip it. Registered in every roster copy; `roster: 33 live / 33 expected`.

**The reply is now built from the artifact.** The artifact already carries everything a reply needs —
the scan line, the lead paragraph, the signal bullets, the source health, the degraded count — so
when the composed reply is unusable (tool-call XML, or nothing at all) the script BUILDS the reply
from the verified file instead of publishing a stub. The names and numbers in the chat then come
from the artifact that was checked, never from a message that was typed. The composer reads the
artifacts' real structure (the fleet writes TL;DR, Bottom line, Worth your attention — not a Signal
heading) and cannot invent the push status or the latency: those say "see the run record".

**derived/source-health** (new builder, 17th in the pipeline): per source, the sessions whose
artifacts name it as failing, the consecutive streak, the failure mode named most often, and a
verdict — RETIRE (failed in >=75% of the sessions: every caller pays a permanent degraded-source
tax), FIX (five consecutive sessions: it still carries data nobody else has) or WATCH. It mines
PROSE, and the three ways it was wrong are now tests: a share-price table row carrying "3,403%" was
read as an HTTP 403, the company name "Block Inc" as "blocked", and "not a screener error" as a
failure. The first run already says what the fleet has been paying: **Cboe's delayed-quote CDN,
403, on 23 of the last 30 sessions** and **Nasdaq, on 23 of 30** — both RETIRE.

**The board now says what it COVERS** ("content through 2026-12-31T18:39:32-0500"), not only when
it was built. This replaces the intraday-rebuild idea: the rebuild cadence is a GitHub Actions cron
and NEITHER credential this fleet holds can write `.github/workflows/` (the PAT and the GitHub App
both refuse it without a workflows scope), so the cadence stays as it is and the board states its
own coverage instead. The cadence patch is kept as `rebuild-derived-intraday.patch` for whoever
has a credential with that scope.

**The repair is visible.** `check_reply.py` adds "- reply: repaired (<what it fixed>)" to the
reply's Push/errors section, so the reader sees it and #94 counts it. The trim was also fixed: it
used to cut the push line and the errors count off the end of a long reply — a reply that reports
no delivery is a new lie, in the one place that must not lie.
