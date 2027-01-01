# Weekly cost board - what each routine actually spent

WEEKLY_COST_BOARD_V1

The procedure for cron **#94 weekly-cost-board** (Monday 06:00 ET). Fetched at RUN time by the
routine's prompt, so a fix here lands with the next fire and needs no redeploy.

**What this routine is.** It publishes what the fleet COST, per routine, for the week that just
ended. Nothing in the fleet measures this today: the run record carries 20 keys and none of them
is tokens or turns, so the only way to learn that one routine spent 46.3M tokens while its
neighbour spent 1.4M was to read the transcripts by hand. That is how the 2026-12-31 numbers in
`docs/IMPROVEMENTS-2027-01-01-reply-contract-and-daily-digest.md` were found - and nobody
would have found the next one.

It **publishes no market data and computes no market number.** It reads the fleet's own sessions
and reports the cost of the work.

---

## STEP 1 - the week's sessions

```bash
# The fleet's sessions are titled "[<DD-MM>] <routine>"; a session whose title starts with
# "[cron]" is a run that never got past its first step.
mcp_invoke tool_name=session_list arguments={"agent_name":"Mavis","limit":100}
```

Keep the sessions whose title starts with `[` and whose date is inside the window (the five
SESSION days that just ended - a week is five boards, not seven calendar days). One routine may
have several sessions: #17 fires twice a day, #26b and #92b are separate slots.

## STEP 2 - what each session cost

For each kept session:

```
mcp_invoke tool_name=session_messages arguments={"session_id":"<id>","limit":200}
```

From the messages, per session:

| field | how |
|---|---|
| `turns` | the number of messages whose `role` is `assistant` |
| `tool_calls` | the sum of `tool_calls` lengths over those messages |
| `tokens` | the sum of `usage.total_tokens` over those messages (it counts the context re-read, which is the honest measure of the work) |
| `output_tokens` | the sum of `usage.output_tokens` |
| `reply_chars` | the length of the LAST assistant message that has text |
| `repairs` | 1 if that last message contains `reply: repaired`, else 0 |

The last field is the fleet's own measure of how often the reply checker had to fix a reply -
the gate added on 2027-01-01. A routine that is repaired often is a routine whose prompt and
its artifact disagree; the board names it.

**If a session has no `usage` block, count it as 0 and say so** - never estimate.

## STEP 3 - the board

Write `cost/<ISO-week>.md` and `cost/<ISO-week>.csv` in the outputs repo,
branch `main`. The CSV has one row per routine:

```
week,routine,runs,turns,tool_calls,tokens,output_tokens,median_reply_chars,repairs
```

The markdown is:

```
---
date: <YYYY-MM-DD>
cron: 94-weekly-cost-board
contract: weekly-cost-board-v1
week: <ISO year-week>
source: the fleet's own session records
---

# Weekly cost board - <week>

**{SCAN LINE}**

## The week in one line
## Cost by routine            (table: routine, runs, turns, tokens, median reply chars, repairs)
## The ones to look at          (the outliers, each with what the week says about it)
## Reply repairs                (how many replies the checker had to fix, and which routines)
## Where the numbers come from
```

Rules:

- **Every number is counted, never estimated.** If a session's usage is missing, the routine's
  row says so.
- **Rank by tokens**, and always print the week total and the per-run average.
- **Name the outlier in one clause** - "3 sessions, 100 turns each: the routine is re-deriving a
  procedure at run time" is a finding; "expensive" is not.
- The median reply length is the readability measure: a routine whose replies run to thousands of
  characters is a routine whose artifact carries the detail better.
- Do not recommend a change in this board. It measures; the humans decide.

## STEP 4 - the push and the reply

Push the two files with the shared helper (`--out cost`), then verify with
`verify_delivery.sh`. The reply is the board's summary in the shared `## DELIVERY` shape:
the scan line, the week's total, the five costliest routines, the repairs count, and the link.
Then run `check_reply.py` and post what it leaves in `/workspace/_reply.md`.
