# IMPROVEMENTS - cron #15 earnings-reaction-scanner (2026-12-03 fire)

## What broke

The shared pipeline `scripts/earnings_reaction_scanner.py` in `karizaco/minimax-cloud-outputs`
(repo main, `SCRIPT_VERSION = "2026-12-02.1"`) emitted the `Move vs guidance change` cell
**two-to-three times** in the scan-leg table writers while the header declared it once:

* the US headline row wrote `guidance_ratio_cell(...)` twice;
* the US QUIET one-liner row wrote it **zero** times;
* the EU/UK row wrote it three times (regions `APAC/Gulf`, `AU`, `EU`);
* the AU (ASX) and APAC/Gulf rows wrote it zero times.

Every row therefore had MORE cells than its header, so every column after the guidance cell
was shifted one to the right. The independent checker
(`tools/check_reaction_artifact.py`, `reaction-checker-2026-11-20.1`) reported **269 violations**:

* `SETTLE` - the EU/UK `settle` cell read the reference date (`2026-12-02`) instead of `live`/`settled`;
* `REFCLOSE` - `ref_close_asof` read `yahoo_chart_daily` instead of a date, on every US row;
* `REFCLOSE` - the AU/APAC rows published no `Session asof`, so their base could not be checked.

The artifact was **NOT published** - the contract gate caught it.

## Second, older defect: two contract rules the pipeline never implemented

The skill spec (`cloud-prompts/skills/earnings-reaction-scanner/SKILL.md`, ARTIFACT FORMAT
CONTRACT v2/v3) requires two things the pipeline did not emit:

1. the US move column must be named **`prior sess %`** (it is the move of the REFERENCE
   session, not today's - a reader who reads it as today's move double-counts);
2. the artifact must say **which rows are US-returnable** (the EU/UK rows are a mid-session
   LIVE snapshot at 08:00 ET and the ASX/APAC rows are closed-session rows).

Both rules have been in the checker since `reaction-checker-2026-11-20.1`, so the
**2026-12-02 artifact also failed** (2 violations). The gap was between the skill spec and the
pipeline, and nobody noticed because the contract gate is per-artifact.

## Fix

Patched and pushed to `karizaco/minimax-cloud-outputs` `main` as
`SCRIPT_VERSION = "2026-12-03.1"`:

* one `guidance_ratio_cell(...)` call per row, with the row's own region
  (`US` / `EU` / `AU` / `APAC/Gulf`), so every row's cell count matches its header;
* the US move column renamed to `prior sess %` in the headline table and the QUIET one-liners;
* the Actionable-read bullet now names the **US-actionable rows (US-returnable)** and states
  that no EU/UK, AU or APAC row is a US-actionable entry.

The 2026-12-03 artifact was regenerated with the fixed build, passed the checker clean
(`REACTION_ARTIFACT_V3`, 6 passes, Pass B2 candidates=72 published=51) and was pushed.

## Lesson for the fleet

A contract that lives in the REPO SKILL and a renderer that lives in ANOTHER REPO drift
silently: the pipeline was "v3-marked" while rendering a v2-shaped table. The checker caught
it only because an independent gate exists - **keep the gate, and fix the renderer, never the
artifact**. A hand-edited artifact would have passed the reader and broken the next fire.

A pipeline change also needs a **version bump**: the pipeline re-execs a shared-repo copy when
it differs byte-for-byte, so a fix pushed without a bump never reaches the fleet.