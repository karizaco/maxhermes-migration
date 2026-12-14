# IMPROVEMENTS — cron #09 — 2026-12-14 — the setup-cohort sentinel, and the scan line cron #09 never had

**Date:** 2026-12-14 (Monday; the 18:30 ET fire)
**Routine:** `#09-stock-screener-daily-sweep-18:30`
**Scope:** `tools/sweep_pipeline.py` (the cron #09 renderer) — and the house DELIVERY format
**Status:** fixed on `main` — the renderer patch and `tools/test_sweep_pipeline_setup_cohort.py`
land together, so the next fire picks them up with no redeploy.

---

## 1. The setup cohort published `+1000000000.0% already moved`

### What was found

The 2026-12-14 fire rendered a line in `daily-sweep.md` like this:

    **The setup cohort in the FOCUS book** (a setup screen fired; least-run first):
    `BHF` (-15.9% already moved), `IREN` (-12.2% already moved), ...
    `ACAD` (+1000000000.0% already moved), `BHFAO` (+1000000000.0% already moved),
    `CEG` (+1000000000.0% already moved), ...

Thirty names carried `+1000000000.0%` where a percentage should have been. The number is not a
move — it is a **missing-value sentinel**, and it is published in the one list the artifact
calls the actionable one:

> These are the names the November audit found that still had move left; the momentum cohort
> of the same books gave the move back.

A sentinel in the ACTIONABLE list is not a cosmetic footnote: a reader scanning for the
least-run setups sees `+1000000000%` on thirty names and cannot tell a data gap from an
extraordinary move without reading the method section.

### Why it happened

`render_daily_sweep_md()` builds the setup cohort like this:

    _am = _r.get("already_moved_pct")
    if _am is None or _am == "":
        _am = None
    _setup.append((_am if _am is not None else 1e9, _sym, _am))

The tuple is `(sort_key, symbol, value)` — the `1e9` is a **sort key**, so that a row with
no value sorts to the END of a list that is ordered "least-run first". But the renderer
unpacked the tuple as:

    for _am, _sym, _am2 in _setup:
        ... (" (%+.1f%% already moved)" % _am) if _am is not None else ""

so it printed the FIRST element — the sort key — where it meant the third. For every row that
had a value the two are the same number, which is why the defect survived: **the bug is only
visible on the rows that are missing a value**, and a missing value is exactly the case the
guard was written for.

The value is legitimately missing on **fresh-book-only rows**: `already_moved_pct` is the
change on the **T+1 screen session**, and a name that fired only on the cron day's own
TradingView bar has no screen-session change to report. On 2026-12-14, 49 of the 799
candidates were fresh-only and 512 of 799 carried an extension label — so the affected
population is large, and it is exactly the population the setup list is made of.

### The fix

One character, in the renderer:

    - ... (" (%+.1f%% already moved)" % _am) if _am is not None else ""
    + ... (" (%+.1f%% already moved)" % _am2) if _am2 is not None else ""

A row with no value now prints its name and no number, which is the honest rendering: the
reader sees that the setup cohort has a member whose screen-session move is not available,
rather than a fabricated magnitude.

### The regression test

`tools/test_sweep_pipeline_setup_cohort.py` renders the artifact from a two-row fixture —
one setup row with a value, one without — and asserts:

- the string `1000000000` appears **nowhere** in the rendered artifact;
- the row with a missing value prints its name with **no** number;
- the row with a value still prints that value (the fix must not silence the real numbers).

**Fault injection:** with the renderer patch reverted, the test fails **4 of 8 checks**
(the three sentinel assertions plus the scan-line ones below). With the patch applied it is
**8/8**. A test that cannot fail is a claim, not a guard.

---

## 2. Cron #09's artifacts carried no scan line

The house DELIVERY format in `cloud-prompts/_shared/PROMPT-BLOCKS.md` item 0 requires the
**scan line** — `**OK · {subject} · {caveat}**` — to be the first line of the chat reply
**and** the first line of the narrative artifact after its H1 title.

Cron #10's `breadth-snapshot.md` has carried one since its artifact contract was written.
Cron #09's renderer had **no slot for it at all**: `render_breadth_md()` and
`render_daily_sweep_md()` read a fixed key list (`headline`, `tldr`, `flags_block`,
`method_block`, …) and had no `scan_line`, so every cron #09 artifact since the format
landed has gone out without one. Checked across the published history: `2026-09-30`,
`2026-10-15`, `2026-11-10`, `2026-11-25`, `2026-12-05` — no scan line in any of them.

The scan line is the first thing a reader sees and it is the line that states the run's
**status** (`OK` / `DEGRADED n` / `SKIPPED` / `FAILED`) and its count of degraded
sources. Its absence on cron #09 means the artifact never says so, and only the chat reply
does.

### The fix

Both renderers now read an optional `scan_line` key and render it immediately under the H1
title:

    live.get("scan_line") or "",

The key is optional, so an older `live.json` (no `scan_line`) still renders — but the row
is then empty, which the artifact's own check does not flag. **A missing scan line is a gap,
not a default**: the routine's `live.json` now always carries it, and the regression test
asserts that it lands directly under the title in BOTH artifacts.

---

## 3. What did NOT change, and why

- **The number of published names is unchanged.** The fix touches only how a missing value is
  rendered. 799 candidates, 12 Focus names, 2 Tier-A names, 12/12 branches complete — the
  same book the fetch produced.
- **The coverage assertion, the regime payload and cron #10's path ownership are untouched.**
  `_regime.json` is still flat schema v2 with all eight keys and a non-empty
  `atr_extensions`; `breadth-snapshot.*` and `_regime-intraday.json` are cron #10's and
  this run did not create, modify or delete them (the content-comparison guard passed).
- **No change to the screen, the gates or the tiering.** This was a rendering defect, not a
  screen defect — the distinction the fleet's own rule draws: a published LABEL must be
  derived from the rows it describes, and here the LABEL (`already moved`) did not match
  the row (no value).
- **The Cboe volatility CDN block (HTTP 403) is NOT a defect of the pipeline.** It is a
  source-level block from this egress, reproduced since 2026-11-19, and the pipeline's Yahoo
  fallback handled it as designed. It is published as `degraded_sources: 1`.

---

## 4. Where this belongs

Per `PROMPT-BLOCKS.md` → "WHERE A FINDING GOES": a defect in a shared script belongs in the
script itself plus a line in the matching `docs/IMPROVEMENTS-*.md`. It does **not** belong
in agent memory — the repo is the durable record, and the next fire fetches the fixed
renderer from the repo. No `cron_update` was needed and no prompt was edited: the fix lands
on the next fire because the pipeline is fetched at run time.
