# IMPROVEMENTS-2026-12-03 — the drift guard read a MONTH-OLD fleet snapshot, and the auditor shares the bug

- **Date:** 2026-12-03
- **Found by:** cron #91 (schedule-drift-guard), the 04:05 ET check
- **Scope:** cron #91's input plumbing, and cron #90's roster check (same root cause)
- **Status:** fixed in this change — detector, prompt recipe, auditor procedure, regression tests

## What was wrong

The sandbox changed the shape of a persisted tool result on **2026-11-24**:

| era | shape of a persisted tool result |
|---|---|
| before 2026-11-24 | `<session_id>/<call_id>/chunks/000000.txt` |
| from 2026-11-24 | `<session_id>/<call_id>.txt` |

The old tree was **not deleted**. So a glob written for the old shape still *matches* — and it
matches the newest file of the OLD tree, which is a **month-old snapshot**. The glob never
failed; it silently returned the wrong generation of data.

Cron #91's recipe was:

```bash
for f in $(ls -t /workspace/.mavis/tool-results/*/*/chunks/*.txt 2>/dev/null | head -20); do
  if grep -q '"tasks"' "$f" 2>/dev/null; then CHUNK="$f"; break; fi
done
```

Measured on 2026-12-03: the newest surviving legacy chunk was **2026-11-23**, while the live
`cron_read view=list` payload sat in the new layout in the same directory. The recipe therefore
handed the detector a **ten-day-old snapshot** of the fleet.

## What it produced

Against that stale snapshot the detector reported **four PHANTOM PROMPT-DRIFTs**:

```
PROMPT-DRIFT 04-reversal-bullish-3:55.md: repo 20637B vs deployed 19402B
PROMPT-DRIFT 15b-earnings-reaction-settlement.md: repo 13471B vs deployed 11064B
PROMPT-DRIFT 26-agentic-pre-market-brief.md: repo 22096B vs deployed 22096B
PROMPT-DRIFT 92b-preopen-catalyst-capture-0950.md: repo 9601B vs deployed 9355B
```

Every one of them was false. The live fleet's 27 deployed prompts are **byte-identical** to the
repo (verified independently: `0 of 27 differ`).

The phantom was not merely noisy — it was **indistinguishable from a real incident**:

- `#04` was reported as differing by 1235 bytes, which is exactly the shape of the **real**
  2026-12-02 contract break (`bonde-artifact-v4` in the deployed prompt vs `bonde-artifact-v5`
  in `tools/reversal_bullish.py`). The stale snapshot *predates* the v5 bump, so it reproduced
  that incident's fingerprint.
- `#26` was reported as differing by **0 bytes** (22096B vs 22096B) — a difference invisible to
  every length check, differing only in the contract marker `v2` vs `v3`.

Acting on the phantom would have been expensive in the direction that matters: the fleet's rule
is *the repo is canonical*, so the natural repair is to **deploy the repo file up**. Doing that
from a stale snapshot means re-deploying a prompt the live scheduler already has, i.e. a
24 KB paste per routine with a real byte-drift risk, to fix nothing.

Cron #90's roster check had the same defect (`auditor-procedure.md` pointed at the legacy
path), so the auditor's live-fleet snapshot could go stale the same way.

## Why it stayed hidden for ten days

Every layer of the guard **accepted the stale file without question**:

- the chunk glob matched a file, so the "file not found" branch never ran;
- the detector parsed it happily, so its input error path never ran;
- the prompt-drift comparison is a *byte* comparison between two things, and the stale
  snapshot's bytes were older than the repo's — so the comparison produced a **plausible**
  result rather than an error.

Nothing in the pipeline compared the snapshot against *when it was taken*. The scheduler always
looks **forward**: every enabled task it reports carries a `next_run` in the future. A payload
whose newest `next_run` is in the **past** was captured before those fires happened, so it is a
**historical record, not the live fleet**. That is a semantic test — a stale file's mtime can be
rewritten, but the `next_run` it carries cannot be faked into the future.

## The fix

1. **`tools/schedule-drift.py`** — the tasks source is now *resolved*, not merely opened:
   - `TOOL_RESULT_GLOBS` covers **both** layouts, and `find_tool_results()` searches both.
   - `snapshot_is_stale()` applies the `next_run` test above.
   - `resolve_tasks_source()` prefers the requested file, but **substitutes** the newest live
     one when the requested file is a historical snapshot, and says so in its first output line
     (`tasks source: <path> ... -- substituted because the requested file was a historical
     snapshot`). If *every* persisted result is historical, the run **errors out** instead of
     reporting a clean fleet.
   - `DEFAULT_RUN_CHUNKS` covers both layouts too, so the conversation-reuse scan finds the
     persisted `view=runs` results under the new layout.
2. **`cloud-prompts/cron-prompts/91-schedule-drift-guard.md`** — the recipe searches both
   layouts and **proves freshness inline** (printing `chunk is fresh` or `STALE SNAPSHOT`).
3. **`cloud-prompts/_shared/auditor-procedure.md`** — the same both-layouts search and the same
   freshness proof, for cron #90's roster check.
4. **`tools/test_schedule_drift_contract.py`** — three new checks: a past-`next_run` payload is
   declared stale; a future-`next_run` payload is not; a payload with **no** `next_run` is not
   declared stale on that evidence alone; and the resolver finds a result in **both** layouts.

## The rule this restores

> A detector's findings are CLAIMS until the input is proven to be the live thing. A stale
> input is not a loud failure — it is a plausible answer about a fleet that no longer exists.

Two generalisable rules came out of it:

- **A glob that matches the wrong generation of data is worse than one that matches nothing.**
  When a storage layout changes, the old tree must be searched *or explicitly ignored* — never
  left to be picked up by a stale pattern.
- **Prove freshness semantically, not by file timestamp.** "Is this the live fleet?" is
  answerable from the data itself (`next_run` in the future), and that test survives copies,
  re-fetches and rewritten mtimes.

## Verification

- The fixed detector, pointed at the **stale** chunk, now reports
  `tasks source: ... (its newest next_run is in the future, so it is the live fleet) --
  substituted because the requested file was a historical snapshot` and then reports
  `prompt drift: 0 of 27 deployed prompts differ from the repo`.
- Fault injection: `snapshot_is_stale()` returns `(True, ...)` for the 2026-11-23 payload and
  `(False, ...)` for the live payload.
- `tools/test_schedule_drift_contract.py`: **39/39 checks behaved correctly** (36 pre-existing,
  all still green, plus the 3 new ones).
- The live fleet was re-verified independently of the detector: 27 routines, roster 27/27, all
  schedules/timezones/session-modes equal to the ground truth, 461 recent runs over 461
  distinct conversations (0 reuse), 0 spec findings, 0 prompt drift.
