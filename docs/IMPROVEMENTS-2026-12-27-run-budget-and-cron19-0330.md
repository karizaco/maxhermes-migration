# IMPROVEMENTS — 2026-12-27: the run budget that paused cron #17, and #19 out of the 05:00–10:00 window

**Date:** 2026-12-27 · **Scope:** cron #91 (prompt + detector), cron #19 (schedule), docs ·
**Evidence:** three MiniMax-agent investigations on 2026-12-27 (scheduler reads, run histories,
session messages), quoted below. **Companion:** outputs repo `scripts/build_run_ledger.py`.

> **Deploy status.** The detector (`tools/schedule-drift.py`) is fetched at run time, so its
> `DISABLED` report is live on the next 04:05 ET fire. The **#91 prompt** (STEP 3b/3c) and the
> **#19 schedule** are live only after a `cron_update`: the repo is updated first, because #91
> resets any live schedule that differs from `tools/schedule-ground-truth.json`.

## 1. Cron #17 stopped, and nothing noticed

On 2026-12-24 cron #17 (`50 9,15 * * 1-5`) flipped to `enabled: false`, `next_run: 0` between its
09:50 fire and 17:10 ET. No session called `cron_update` (every session in the window was read);
the schedule and timezone were intact. The 15:50 pre-close board, #17b's settlement and the
following boards did not happen. #91's 12-25 and 12-26 runs reported the fleet as matching,
because `schedule-drift.py` compared schedule and timezone only.

## 2. The cause: a per-task run budget

`run_count` is a **budget**: #17 paused at 75 recorded runs of a `run_count` of 75, and its own
run's reply said it had "fired 50 times ... auto-paused". The scheduler exposes no limit, remaining
or expiry field (`cron_create`/`cron_update` schemas and the `view=detail` keys were read in full).

| Action (2026-12-27) | `run_count` |
|---|---|
| re-enable #17, which the platform had paused | 75 → **125** |
| schedule-only `cron_update`, archive-flip-monitor-daily (budget left) | 50 → 50 |
| `enabled: true` on the same, already enabled | 50 → 50 |
| pause then resume the same | 50 → 50 |

So a budget cannot be topped up early; a paused task must be re-enabled promptly. Remaining budget
(`run_count − recorded runs`) on 2026-12-27: archive-flip-monitor-daily 4 (fires 3×/day), #90 and
#91 13 (daily), most weekday routines 23–24 (≈ 2027-01-28), #17 50 after the top-up.

`enabled: true` **works** now (`{"ok": true}`, verified) — the `enabled: Expected boolean` note in
`cron-ops.md` dated from October/November and is corrected.

## 3. What changed

| File | Change |
|---|---|
| `tools/schedule-drift.py` | `check_disabled()`: a ground-truth routine with `enabled: false` is a `DISABLED` finding (output and REPLY BLOCK); a ground-truth `"enabled": false` is a deliberate pause and never a finding. Test: `tools/test_schedule_drift_disabled.py` |
| `cloud-prompts/cron-prompts/91-schedule-drift-guard.md` | STEP 3b re-enables every `DISABLED` routine (`enabled: true` + its ground-truth schedule and timezone) and verifies it; STEP 3c reports the guard's OWN remaining budget on every reply and a `RENEW` line at ≤ 3, because nothing re-enables #91 itself. Rules 3 and 8 corrected |
| `cloud-prompts/cron-ops.md` | the run budget; `enabled: true` works |
| #19 everywhere it is stated | `0 6 * * 1-5` → `30 3 * * 1-5` (below) |

## 4. Cron #19 moves from 06:00 to 03:30 ET

The Token Plan's 5-hour window runs out in the **05:00–10:00 ET** period: on 6 of 16 weekdays
(12-10, 12-11, 12-16, 12-22, 12-23, 12-24) the first 2056 came between 08:34 and 09:55 ET, and
recovery was at **10:00 ET every time** — the same boundary as the provider's own reset stamp
(`resets at ...T15:00:00Z`, 10:00 EST). The blocked routines (#92b, #07, #92a) are the cheap tail;
the window is spent by the heavy early routines. #19 is the largest one that can move (median
16.5M tokens per session, peak context 839k), its name carries no time and its gate pins none.

**03:30, not 00:15 (the agent's proposal):** #19's "Already reported" table exists for the
European morning wave (07:00–09:00 CET = 01:00–03:00 ET); at 00:15 those names would read
`pending`. 03:30 keeps them, leaves ~90 min of slack before 05:00 (the routine has run as long as
107 min), and stays clear of #23 (22:30) and the overnight resumes. **#90 was not moved**: it
audits YESTERDAY by the wall clock, and at 01:15 it would run before the 03:59–05:35 resumes and
report late deliveries as missing.

Expected effect: about 19% less demand in the 05:00–10:00 window. Not a full fix — on 12-10 and
12-11 the block began at 08:34. The outputs repo's run records (from 2026-12-28) measure it.

Changed: `tools/schedule-ground-truth.json`, `tools/deploy_prompts.py`,
`cloud-prompts/_shared/auditor-procedure.md` (roster row + a SCHEDULE CHANGES entry),
`cloud-prompts/_shared/slot-policy.json`, the #19 prompt's SCHEDULE block and its skill. Still to
regenerate from the live scheduler after the `cron_update`: `cloud-prompts/cron-prompts/README.md`
(`tools/gen_index.py`) and `ROSTER.md`/`roster.json` (`tools/gen_roster.py`).
