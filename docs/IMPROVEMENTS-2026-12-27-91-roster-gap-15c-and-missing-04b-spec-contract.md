# 2026-12-27 — cron #91: the roster gap on #15c, and #04b's missing spec contract

Found by cron #91 (the schedule-drift guard) on its 2026-12-27 04:05 ET fire. The fleet's
schedules, prompts and conversation hygiene were all clean; what the guard found was that
**two routines were checked by less than they should have been**.

## 1. #15c was live but absent from EVERY roster copy — checked by nothing

`15c-earnings-reaction-bell` (the 16:05 ET bell slot that re-reads #15b's path through the
US close) went live on the scheduler on 2026-12-24 at 10:43 UTC. It was never added to the
ground truth, so **cron #91 skipped every check on it** — schedule drift, prompt drift,
spec drift and conversation hygiene all skipped it, silently, every day. Cron #90's
`tools/auditor_roster_check.py` independently reported the same gap as
`roster_gap: 15c-earnings-reaction-bell.md (task 477395683414320) is live but not in
schedule-ground-truth.json`.

The routine itself was HEALTHY the whole time — this is a monitoring gap, not a routine
defect:

- live schedule `5 16 * * 1-5` America/New_York, `session.mode=new`
- its deployed prompt was **byte-identical** to the repo blob (SHA-256 verified)
- both of its fires (2026-12-24 Thu, 2026-12-25 Fri) ran; the 12-25 fire correctly
  skipped on the 2026-12-25 NYSE full closure and wrote its skip marker
  (`refs/skipped-markers/2026-12-25_SKIPPED_earnings_reaction_bell.md`)

### The repair — all FIVE roster copies, not just the ground truth

Adding the routine to the ground truth alone would have been **half a fix that manufactures a
new finding**: `auditor_roster_check.copy_drift()` compares the ground truth against the
other three copies, so a ground-truth-only edit produces three `roster_desync` gaps in cron
#90's next audit. The five places were:

| copy | what it holds | the edit |
|---|---|---|
| `tools/schedule-ground-truth.json` | `routines` + `spec_contracts.routines` | schedule `5 16 * * 1-5`, tz `America/New_York`, mode `new`; spec `tools/check_reaction_artifact.py`, marker `REACTION_ARTIFACT_V2` |
| `tools/deploy_prompts.py` | `TASKS` (task_id + schedule) | `("477395683414320", "5 16 * * 1-5")` — without a row the deploy harness can neither deploy nor byte-verify the routine |
| `tools/gen_roster.py` | `ARTIFACTS` (output path) | `earnings/{date}-reactions-bell.md` — without a row the generated README index and `ROSTER.md` cannot show its output path |
| `cloud-prompts/_shared/auditor-procedure.md` | STEP 4 roster table + the staleness list | a STEP 4 row and a staleness entry, so #90 actually checks the artifact |
| `cloud-prompts/_shared/push_artifact.sh` | the path to NN derivation table | `earnings/*-reactions-bell.md) _NN=15c; _NM=earnings-reaction-bell` — without a row the commit subject has no routine number and #90's triage reports a DELIVERED artifact as MISSING |

The README index is GENERATED (`tools/gen_index.py`) from the ground truth + the live
scheduler + `gen_roster.py`, so it was regenerated rather than hand-edited. That
regeneration also picked up **two pre-existing staleness errors the hand-kept table had**:
`#25` was listed as `0 9 * * 1-5` (the ground truth says `45 8 * * 1-5`), and `#17b` was
missing from the table entirely.

## 2. #04b had NO spec contract — a PRE-EXISTING repo defect

`tools/test_schedule_drift_contract.py` was **RED before this change**, on exactly one
check: `no spec contract for: ['04b-reversal-bullish-settled.md']`. #04b was in the ground
truth's `routines` but had no entry in `spec_contracts.routines`, so the detector could not
check it for spec drift or for a lost capability marker — the one routine whose procedure
silently drifted would not have been reported.

`#04b` fetches the SAME run-time spec as `#04` (`cloud-prompts/skills/stock-screener-suite/SKILL.md`)
and its liveness marker is the same `reversal_bullish` token, which is still present in the
bundle. The entry was added on that basis. The repo's own contract test is the fastest way
to spot this class of defect — it fails on the same entry the detector would flag.

## Verification

- `tools/schedule-drift.py` against the live fleet: `roster: 31 live / 31 expected`,
  `schedule_drift=0`, `unknown=0`, `missing=0`, `spec_findings=0`, `prompt_drift=0`
- `tools/auditor_roster_check.py`: `roster_gap=0`, `roster_copy_drift=0`
- `tools/gen_index.py --check`: `OK: README index matches the ground truth`
- `tools/test_schedule_drift_contract.py`: green (was RED on #04b before this change)

## The lesson this repeats

**A routine that is live but missing from the ground truth is checked by NOTHING** — not the
schedule, not the prompt drift, not the conversation guard — while the report still reads
"all routines match". That is the third failure mode of this guard (the first two: the
day-of-week corruption and the fixed-conversation binding), and it is the one that hides
best, because a routine nobody checks looks exactly like a routine that is fine.

The ground truth is not a checklist to be maintained casually: **every live routine needs an
entry, and every entry needs a matching row in each of the other copies.** Half an edit is
worse than none — it moves the failure from one check to another.
