# IMPROVEMENTS - cron #05 eod-international-daily (2026-12-09)

## The index-levels table: percentage-only change, sorted highest first

**Requested by the user on 2026-12-09.** The chat reply's index-levels table and the
summary's own index levels table now:

- show the **change as a percentage only** (`+0.65%`, `-0.51%`) - never an absolute point change;
- use the column order **`region | change | index | close`** in the chat reply (the summary's table keeps
  `Region | Index | Close | Change | Session date | Source`, because the session date and the source
  cell are load-bearing provenance and have nowhere to go in a four-column table);
- are **sorted by percentage change, highest first**.

### Why the absolute change was dropped from the cell

The absolute point change was a trap on this routine. On 2026-12-08 the quote feed's
prior close for the TAIEX (`^TWII`) and the ASX 200 was still 4 December's, so a cell that carried the
feed's own change field would have printed **-4.85% for Taiwan** and **-0.28% for Australia** -
sessions that did not happen. The published change is computed on the prior session's
PUBLISHED close (38,886.28 and 9,142.10), and the absolute figure sat next to the
percentage, inviting a reader to use the wrong one. Percentage-only removes the
ambiguity; the point change stays derivable from the close and the prior close, both
of which remain in the artifact.

### Where the change lives

- `cloud-prompts/cron-prompts/05-eod-international-daily.md` - the chat-reply table line and the
  REPORT FORMAT's index-levels table contract. **This is the deployed prompt**, so it
  needed the full repo -> push -> `cron_update` -> SHA-256 verify loop.
- `cloud-prompts/skills/eod-watchlist-snapshot/SKILL.md` - the "The summary.md skeleton" index-levels
  bullet and a new "The chat reply's index-levels table" subsection. A skill edit needs
  no `cron_update`: the prompt fetches the skill at run time, so the next fire reads the new
  text directly.

### Verification

- repo blob == deployed prompt before the edit: 18,987 bytes,
  SHA-256 `445f641d0d5d2adecf0736917615eebae74983048ef9a9c33d98c9f2f21bc84a` (triple match with the live
  task 457951662133387).
- after the edit: 19,421 bytes, SHA-256
  `b0f5a3958b62042b73da5a8add8548aa84e9732d86078e823b5bda3912bddfa8`, re-read from the platform and
  compared byte for byte.
