# Investigation — the Token Plan 5-hour usage window on weekdays (2026-12-03 → 2026-12-24)

**Date:** 2026-12-27 · **Scope:** read-only; no schedule, prompt or artifact was changed in this step.
**Question:** where does the Token Plan 5-hour usage window (error 2056) run out on weekdays, so we can decide whether any cron schedule should move?

**Sources:** `cron_read view=list` on the live fleet (31 tasks, agent_name "Mavis"); `cron_read view=runs` for
every routine that fires on a weekday (16 weekday dates, 410 runs); `session_messages` on the run session for all
35 2056 runs plus 52 clean runs sampled across every routine (2 per routine); and
`cloud-prompts/_shared/quota_check.sh` from this repo.

## Bottom line

- **The window runs out in the 08:30-09:50 ET pre-open cluster on 6 of the 16 weekdays in the range**
  (12-10, 12-11, 12-16, 12-22, 12-23, 12-24). The first 2056 of a day lands between **08:34 and 09:50 ET**.
- **It clears by 10:00 ET on every one of those days**: the 10:00 #12 fire succeeded on all six, and on 12-10
  the blocked sessions resumed at **10:01**. The reset is pinned to the same clock time (10:00) regardless of
  when the day started, which fits **fixed 5-hour periods (05:00-10:00, 10:00-15:00, ...)** better than a
  rolling window anchored on first use (04:05 → would reset ~09:05).
- **The routines taking the 2056 hits are the tail of the pre-open cluster, not the heavy ones**: #92b 09:50
  (6 days), #17 09:50/15:50 (6), #07 09:45 (5), #26 08:30 / #26b 09:20 / #25 08:45 (3 each), #08 08:34 (2),
  #92a 08:30 (1), #20/#04b/#05/#16/#17b/#09 (1 each, all on 12-11).
- **The heavy consumers that fill the 05:00-10:00 budget** are #17 09:50 (~17.5M tokens/session, currently
  `enabled: false`), #19 06:00 (~16.5M), #26b 09:20 (~13.8M, max 55M), #26 08:30 (~12.9M, max 36.8M),
  #25 08:45 (~10.7M, max 32.5M), #15 08:00 (~8.9M), #02 06:30 (~7.6M), #08 08:34 (~5.9M), #90 07:00 (~4.9M).

## 1. Where the blocks start and end (per date)

| Date | First 2056 (ET) | Blocked slots | Next slot after the block |
|---|---|---|---|
| 2026-12-03 | — | none | all slots OK |
| 2026-12-04 | — | none | all slots OK |
| 2026-12-07 | — | none | all slots OK |
| 2026-12-08 | — | none | all slots OK |
| 2026-12-09 | — | none | all slots OK |
| 2026-12-10 | 08:34 | 08:30, 08:34, 08:45, 09:20, 09:45, 09:50 | 10:00 #12 |
| 2026-12-11 | 08:39 | 08:30, 08:34, 08:45, 09:20, 09:45, 09:50, 16:00, 16:25, 16:30, 16:35, 17:10, 18:30 | 22:30 #23 |
| 2026-12-14 | — | none | all slots OK |
| 2026-12-15 | — | none | all slots OK |
| 2026-12-16 | 09:50 | 08:30, 09:45, 09:50 | 10:00 #12 |
| 2026-12-17 | — | none | all slots OK |
| 2026-12-18 | — | none | all slots OK |
| 2026-12-21 | — | none | all slots OK |
| 2026-12-22 | 09:55 | 09:50 | 10:00 #12 |
| 2026-12-23 | 09:46 | 09:45, 09:50 | 10:00 #12 |
| 2026-12-24 | 09:26 | 08:45, 09:20, 09:45, 09:50 | 10:00 #12 |

Reading the table: on 12-10, 12-16, 12-22, 12-23 and 12-24 the next slot after the block is **10:00 #12**, and
it succeeded every time. On 12-11 the 10:00 #12 also succeeded while the blocked morning sessions were still
un-resumed; the 16:00-18:30 slots then hit 2056 again (the 15:00-20:00 period), and 22:30 #23 succeeded.

**Platform auto-resume is NOT the window reset.** Blocked sessions were resumed with the platform prompt
("resume work" / "resume the work") at 10:01 (12-10), 10:24 (12-11 #07/#17), 11:34 (12-16), 14:03 (12-11 #92b),
20:51 (12-24), 21:39 (12-23), 03:59-05:35 next day (12-11) — hours after other routines were demonstrably
running on the same account (12-24: #15b at 12:15 and #15c at 16:05 succeeded while five sessions stayed
blocked until 20:51). So a block ends at the window reset; the session may not be retried until much later.
The stall minutes below are therefore resume lag — when the agent turn actually started again.

## 2. The table — date x routine (stall minutes, 2056 flag)

Legend: `B<n>` = run ended on 2056 (Token Plan usage limit reached) and the working turn restarted **n** minutes
after its scheduled fire (measured from the session resume message); `B` = 2056, no resume observed; `B?` = 2056,
session history truncated at 100 messages so the resume instant is not readable; `B(final)` = the run finished its
artifact and pushed it, and the 2056 only hit the closing reply (12-22 #92b); `0` = clean, stall 0 (measured);
`·` = clean per the run record, stall not individually measured (every sampled clean run — 52 across all
routines and dates — had stall 0-1).

| Routine (slot ET) | 12-03 | 12-04 | 12-07 | 12-08 | 12-09 | 12-10 | 12-11 | 12-14 | 12-15 | 12-16 | 12-17 | 12-18 | 12-21 | 12-22 | 12-23 | 12-24 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 91 (04:05) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 19 (06:00) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 02 (06:30) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 90 (07:00) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 15 (08:00) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 26 (08:30) | · | · | · | · | · | B91 | B1200 | · | 0 | B184 | · | · | · | · | 0 | · |
| 92a (08:30) | · | · | · | · | · | B92 | · | · | · | 0 | · | · | · | · | 0 | · |
| 08 (08:34) | · | · | · | · | · | B87 | B1261 | · | · | 0 | · | · | · | · | 0 | · |
| 25 (08:45) | · | · | · | · | · | B106 | B | · | · | 0 | · | · | · | · | 0 | B727 |
| 26b (09:20) | · | · | · | · | · | B42 | B? | · | · | 0 | · | · | · | · | 0 | B691 |
| 07 (09:45) | · | · | · | · | · | B17 | B39 | · | 0 | B110 | · | · | · | 0 | B715 | B667 |
| 17 (09:50) | · | · | · | · | · | B12 | B34 | · | · | B? | · | · | · | B? | B? | B662 |
| 92b (09:50) | · | · | · | · | · | B | B253 | · | 0 | B105 | · | · | 0 | B(final) | B710 | B662 |
| 12 (10:00) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 15b (12:15) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 10 (14:00) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 04 (15:55→15:40) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |
| 17 (15:50) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | skip |
| 20 (16:00) | · | · | · | · | · | · | B813 | · | · | 0 | · | · | · | · | 0 | · |
| 04b (16:25) | — | — | — | — | — | — | B695 | · | · | 0 | · | · | · | · | 0 | · |
| 05 (16:30) | · | · | · | · | · | · | B690 | · | · | 0 | · | · | · | · | 0 | · |
| 16 (16:35) | · | · | · | · | · | · | B685 | · | · | 0 | · | · | · | · | 0 | · |
| 17b (17:10) | · | · | · | · | · | · | B | · | · | 0 | · | · | · | · | 0 | · |
| 09 (18:30) | · | · | · | · | · | · | B | · | · | 0 | · | · | · | · | 0 | · |
| 23 (22:30) | · | · | · | · | · | · | · | · | · | 0 | · | · | · | · | 0 | · |

`skip` = the 12-24 early-close policy declined the 15:50 #17 fire (no 2056 involved). #04 moved from 15:55 to 15:40 mid-range.

Two 2056 events fall outside the morning block: 12-11 16:00-18:30 (the 15:00-20:00 period, after #12/#15b/#10/#04/#17
had run) and 12-10 #25, which was blocked at its 08:45 fire, resumed at 10:31 and was blocked AGAIN at 11:48 — the
10:00-15:00 period ran out after the 10:00 #12 and the 10:01 resume burst of six sessions.

Rows: #91 04:05, #19 06:00, #02 06:30, #90 07:00, #15 08:00, #26 08:30, #92a 08:30, #08 08:34, #25 08:45,
#26b 09:20, #07 09:45, #17 09:50 and 15:50 (one task, `50 9,15`), #92b 09:50, #12 10:00, #15b 12:15, #10 14:00,
#04 15:40, #20 16:00, #04b 16:25, #05 16:30, #16 16:35, #17b 17:10, #09 18:30, #23 22:30. #13 (Wed 14:00) and
`archive-flip-monitor-daily` (00:00/08:00/16:00 daily) also run but had no 2056 in the range; #06, #14, #22, #01
are weekend-only; #17b, #15c and #04b started mid-range so early cells are `—`.

## 3. What the runs consumed (tokens / context)

The platform does **not** publish a per-run token total in `cron_read view=runs` (it reports only dispatch
timestamps and the error); the numbers below are summed from the per-message `usage` and `context_usage` fields
in `session_messages` for the sampled sessions (n). Sessions whose read hit the 100-message cap (`more=1`) are
marked `*` — their totals are a floor, not the full run.

| Routine | n sampled | median total tokens | max total tokens | median peak context | max peak context |
|---|---|---|---|---|---|
| 17 | 8* | 17.5M | 37.9M | 272k | 464k |
| 19 | 2* | 16.5M | 18.5M | 631k | 839k |
| 12 | 2* | 14.9M | 24.6M | 234k | 327k |
| 26b | 5* | 13.8M | 55.0M | 245k | 629k |
| 26 | 5* | 12.9M | 36.8M | 295k | 833k |
| 05 | 3 | 12.0M | 12.8M | 262k | 262k |
| 20 | 3* | 11.5M | 18.0M | 167k | 262k |
| 25 | 5* | 10.7M | 32.5M | 269k | 835k |
| 15 | 2 | 8.9M | 13.4M | 231k | 340k |
| 02 | 2 | 7.6M | 11.0M | 235k | 286k |
| 23 | 2 | 7.3M | 9.3M | 238k | 286k |
| 17b | 3 | 6.5M | 10.7M | 151k | 185k |
| 10 | 2 | 6.3M | 10.4M | 166k | 196k |
| 08 | 4 | 5.9M | 13.6M | 161k | 244k |
| 15c | 1 | 5.8M | 5.8M | 164k | 164k |
| 15b | 2 | 5.6M | 6.7M | 153k | 153k |
| 90 | 2 | 4.9M | 6.7M | 216k | 294k |
| 04b | 3 | 4.8M | 7.5M | 162k | 185k |
| 04 | 2 | 4.4M | 4.9M | 143k | 165k |
| 09 | 3 | 4.3M | 4.3M | 144k | 172k |
| 92b | 8 | 2.1M | 4.6M | 108k | 229k |
| 92a | 3 | 2.1M | 6.2M | 98k | 152k |
| 16 | 3 | 2.1M | 2.4M | 104k | 112k |
| 13 | 2 | 1.9M | 2.3M | 142k | 160k |
| 07 | 7 | 1.8M | 2.7M | 91k | 110k |
| 91 | 2 | 0.6M | 0.6M | 55k | 60k |

Heaviest single sessions in the sample: #26b 2026-12-11 09:20 — 55.0M tokens, 629k context; #17 2026-12-16
09:50 — 37.9M / 464k; #17 2026-12-22 09:50 — 37.7M / 415k; #26 2026-12-16 08:30 — 36.8M / 833k; #25 2026-12-10
08:45 — 32.5M / 835k; #12 2026-12-16 10:00 — 24.6M / 327k. Heaviest context observed: #19 2026-12-16 06:00 —
839k of a 1M window.

Straight read of the 05:00-10:00 budget: #19 16.5M + #02 7.6M + #90 4.9M + #15 8.9M + #26 12.9M + #92a 2.1M
+ #08 5.9M + #25 10.7M + #26b 13.8M + #07 1.8M + #92b 2.1M + #91 0.6M ≈ **88M tokens of median demand** in the
window (plus ~17.5M from #17 while it was enabled).

## 4. Do the blocks line up with a rolling 5-hour window?

Evidence for a **fixed 5-hour period boundary at 10:00 ET** (periods 05:00-10:00, 10:00-15:00, 15:00-20:00,
20:00-01:00):

- On every blocked date the first slot after the block is 10:00 #12, and it succeeded on all six dates
  (12-10, 12-11, 12-16, 12-22, 12-23, 12-24).
- 12-10: the blocked sessions auto-resumed at **10:01** — one minute after the boundary.
- The day first consumer is #91 at 04:05 (0.6M, finishes 04:07). A window rolling from first use would reset
  ~09:05 and drift with the day; the observed reset does not move.
- 12-11: the 16:00-18:30 block clears before the 22:30 #23 fire — consistent with a 15:00-20:00 period.

What does **not** fit a rolling model: a rolling window would clear gradually as the oldest usage ages out
(04:05 usage at 09:05, 06:00 usage at 11:00), with the exhaustion time varying day to day. Instead the
exhaustion time moves (08:34, 08:39, 09:26, 09:46, 09:50) while the recovery is always 10:00.

Caveat: only the 10:00 boundary is anchored by two independent observations (the 10:00 #12 success and the 10:01
12-10 resume). The other period boundaries are inferred from the 12-11 afternoon block and are the best fit,
not a documented platform guarantee.

## 5. quota_check.sh

Run from the repo (`sh cloud-prompts/_shared/quota_check.sh`, this session, 2026-12-27):

```
quota: probe unavailable (MINIMAX_API_KEY is not set) - proceeding; the 5-hour window cannot be checked
```

`MINIMAX_API_KEY` is not present in this sandbox and is not one of the two platform secrets
(`PIPEWORX_API_KEY`, `GITHUB_TOKEN`), so the probe fails open by design — it reports **no** remaining share and
**no** reset time. That is the same gap as `docs/BUGREPORT-minimax-2056-reset-time-dropped.md`: the API body
carries a reset timestamp but the platform `42212: ... (2056)` message drops it, so the reset time can only be
inferred from which fires succeed (section 1).

## 6. Recommendations (at most two)

Both are schedule-only and neither touches a name-locked routine. Both move work OUT of the 05:00-10:00
window; under either a fixed 10:00 boundary or a rolling model the moved usage no longer competes with the
08:30-09:50 fires.

### 1. Move #19 earnings-reminder-daily from 06:00 → 00:15 ET (schedule `15 0 * * 1-5`)

- **Evidence:** #19 is the largest early-window consumer — median **16.5M tokens** per session (14.5M on 12-16,
  18.5M on 12-23), peak context **839k** (84% of the 1M window) — and it sits inside the 05:00-10:00 budget
  six hours before the block. Removing it cuts ~19% of that window median demand.
- **Why it is safe:** no time in its name (`19-earnings-reminder-daily.md`), single schedule (`0 6 * * 1-5`), so
  it is a plain `cron_update`, not a delete-and-recreate. 00:15 is still before the US open and after #23
  (22:30) has published, so the reminder still lands before the pre-market brief (#26 08:30).
- **Expected effect:** 12-22 and 12-23 were marginal (12-22 #92b only failed its closing reply; 12-23 #07 failed
  at 09:46 needing ~1.8M) — freeing 16.5M should flip both. 12-10/12-11/12-16 were deeper exhaustions and may
  still block on very heavy days.

### 2. Move #90 delivery-auditor from 07:00 → 01:15 ET (schedule `15 1 * * *`)

- **Evidence:** #90 consumes a median **4.9M tokens** inside the same window (07:00, runs ~7-33 min), after #23
  has published at 22:30 the night before and before #91 at 04:05. It is an ops routine with no market-clock
  dependency and no time in its name (`90-delivery-auditor.md`, daily `0 7 * * *`), so it is a plain `cron_update`.
- **Expected effect:** another ~5% off the 05:00-10:00 budget, and it removes a consumer from the 06:00-09:50
  run-up where the last ~15 minutes decide whether #07/#92b are blocked.
- **Caveat:** 01:15 leaves less slack after a delayed #23; if #23 stalls past 01:15 the audit catches it the next
  day. If that is unacceptable, 03:00 is the alternative (still outside 05:00-10:00).

**Not recommended without more work (name lock / shared task):** moving #07 (09:45), #26b (09:20), #92a (08:30),
#92b (09:50) or #04 (15:40) requires a **delete-and-recreate** because the time is in the name/file path; #17
shares one task (`50 9,15`) across its two fires, so splitting its 09:50 half also needs a delete-and-recreate —
and #17 is currently `enabled: false`, so its 09:50 hit is already retired.

## 7. Caveats and what is not measured

- **Stall minutes for clean runs** are measured on the 52-run sample only (all 0-1 min); the rest are marked
  `·`. `cron_read view=runs` records dispatch (`started_at_ms` = scheduled second), never the turn start — only
  the session first message does, and reading all 410 sessions was beyond this step budget.
- **Session history is capped at the most recent 100 messages** (`session_messages`); for five 2056 sessions the
  early part (including the fire-time error) is not readable, marked `B?`.
- **Token totals** are summed per message and are a floor for sessions that hit the 100-message cap (`*`); the
  platform exposes no per-run aggregate.
- **quota_check.sh** gives no numbers without `MINIMAX_API_KEY` (section 5).
- The fixed-vs-rolling conclusion rests on the 10:00 boundary and the 12-11 afternoon block; it is a best fit,
  not a documented platform guarantee.
