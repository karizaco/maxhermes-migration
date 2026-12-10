# 2026-12-10 - cron #20: a background bash task is killed at 1800 s, and the settle loop dies with it

## What happened

The 2026-12-10 fire (16:00 ET, session 2026-12-10) ran the pipeline as a background bash task:
the settle probe (`fetch_eod_settled.py`) needs 30-50 minutes on its own, so it cannot fit in a
foreground call. The task was killed **at 30 minutes**, mid-probe, and the stage produced nothing:
`history.jsonl` and `settle_map.json` are written only when the script exits, so six completed
probe rounds (21:09 -> 21:31 UTC) were discarded and the run restarted the settle from pass 1.

**The cap is 1800 s on a background bash task as well as a foreground one**, and it is not
announced in the failure: the task reports "failed" with no exit status and no message naming
the timeout, so the natural reading is "the script crashed".

## Why this is worth a rule and not an anecdote

The discarded work was the *expensive* part of the session (the settle), and it was lost
silently. A routine whose total runtime exceeds 30 minutes will lose a random fraction of its
work on a routine basis, and the loss is invisible unless the operator knows the cap exists.

## The rule

**Any stage that can exceed ~25 minutes must be launched DETACHED from the tool call**, so the
tool's own timeout cannot reach it:

    setsid nohup bash /workspace/stage_all.sh > /workspace/work/pipeline.log 2>&1 < /dev/null &

and the agent then polls the LOG with short foreground reads. Verified 2026-12-10: the detached
pipeline survived a foreground tool abort and ran to completion (settle -> repair -> venue ->
consolidated -> base -> derive -> report -> gate -> push) while the agent polled.

Two corollaries:

- **Chunk the work so each chunk is smaller than the cap** where that is possible. The settle
  script's own `--max-rounds` bounds its runtime; on 2026-12-10 the feed had already gone quiet
  (the second attempt exited after 2 rounds), so the settle was 6 minutes, not 45. A later probe
  start is cheaper than a probe that gets killed.
- **Never pipe a long-running stage through the tool's shell** (`cmd &` inside a foreground call
  still leaves the call waiting on the child's stdout).

## A second, smaller defect found on the same fire

`build_eod_report.py --close-basis` was passed through a shell string containing an apostrophe
("the venue's settled ..."). The quoting broke and the argument reached the builder with embedded
newlines, which split the `## Coverage` table's `close` row across three physical lines. The
GATE still passed 34/34 - the checker does not assert that a Coverage row occupies one line - so
a malformed table shipped silently.

**Rule: pass the report builder's long prose arguments from a Python `subprocess` argv list, not
through a shell command line.** A prose argument with an apostrophe is a normal string; it is not
a special character.