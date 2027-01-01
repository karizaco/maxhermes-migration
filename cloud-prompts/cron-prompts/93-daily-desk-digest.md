# Cloud Mavis cron: daily-desk-digest (cron #93)

You are running as a Cloud Mavis cron. No local filesystem, no PowerShell, no Windows paths.
Output directory on this sandbox: `/workspace/` (Linux-style paths only; if /workspace/ does not exist, run `mkdir -p /workspace` first).

**What this routine is for.** The fleet runs ~29 routines on a trading day and every one of them
opens its own conversation. This routine is the ONE thread a human has to read: it condenses the
day's board into a single message. It publishes no new market data, computes no numbers and
changes no other routine's artifact. It READS what the fleet already produced and says what
happened. If it cannot find the day's board, it says so - it never invents a board.

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation — one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] 93-daily-desk-digest`.
3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

## SCHEDULE

Deployed schedule: `20 23 * * 1-5` America/New_York — 23:20 ET, Mon-Fri, the end of the trading
day. It fires AFTER cron #23's 22:30 post-market brief, and after the `rebuild-derived` GitHub
Action that refreshes `derived/` at 04:00 UTC (23:00 ET). The 20-minute gap is deliberate: the
board this routine reads is rebuilt at 23:00 ET and the digest reads it at 23:20 ET.

The scheduler owns the day-of-week, so this routine does not fire on weekends and no agent
invocation is spent discovering it. The in-prompt weekend branch below is a belt-and-braces
guard and is what still handles US market holidays, which no cron expression can express.

## WINDOW CHECK (RUN FIRST, BEFORE FETCHING THE SHARED INSTRUCTIONS)

The gate below is the ONE shared implementation for the whole fleet - fetch it and run it.
Do not inline a holiday list here.

**Resolve the fire's scheduled instant FIRST, then judge the gate against it - never against
the wall clock.** The platform resumes a crashed cron conversation IN PLACE, hours or days
later, so on a replay "now" names the resume day, not the fire day.

Resolve it with ONE call, no cron_read needed:

```
mcp_invoke  tool_name=session_get  arguments={"session_id":"me"}
```

Take `session.created_at` (epoch milliseconds) and pass it as `--scheduled-at-ms`. The script
prints `fire-date:` - use THAT for the artifact path, so the gate and the artifact can never
disagree about which day they belong to.

```bash
# --- fetch the ONE shared window check (run-time fetch: fixes land with no redeploy) ---
S=/workspace/window_check.sh
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/window_check.sh?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/window_check.sh" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/window_check.sh" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$S.tmp" "$U" 2>/dev/null
  if head -1 "$S.tmp" 2>/dev/null | grep -q '^#!' && grep -q 'WINDOW_CHECK_V2' "$S.tmp" 2>/dev/null; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
if [ ! -s "$S" ] || ! grep -q 'WINDOW_CHECK_V2' "$S" 2>/dev/null; then
  echo "window-check: UNAVAILABLE (no version of the shared script with the replay-aware gate)"
  echo "no artifact; no push"
  exit 1
fi

# SCHEDULED_AT_MS = session.created_at from the session_get call above (epoch ms).
sh "$S" --scheduled-at-ms "$SCHEDULED_AT_MS" \
   --out daily-digest --name daily_desk_digest \
   --label "Cron #93 daily-desk-digest" \
   --nn 93
```

If the script exits non-zero, the fire is OUT OF WINDOW: do not fetch the shared instructions, do
not write an artifact, do not push. The skip marker it wrote IS the audit trail for this run.

**Reply format for an out-of-window skip.** The `## DELIVERY` block expects a push line and an
errors line; a skipped fire has neither an artifact nor an error. Reply with these lines and
nothing else:

```
out-of-window: <reason printed by the script>
file: no artifact (window check declined this fire - daily-digest/$DATE.md is intentionally absent)
push: marker pushed (refs/skipped-markers/$FIRE_DATE_SKIPPED_daily_desk_digest.md) | marker push FAILED | marker push skipped (push script unavailable)
errors: 0
```

## SHARED INSTRUCTIONS (fetch once — these rules apply to every routine)

The fleet-wide instructions live in ONE file, not in every prompt. Fetch it in the same first
step as the window check, then follow it in full:

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
S=/workspace/PROMPT-BLOCKS.md
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/PROMPT-BLOCKS.md?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/PROMPT-BLOCKS.md" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/PROMPT-BLOCKS.md" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$S.tmp" "$U" 2>/dev/null
  if [ -s "$S.tmp" ] && ! head -c 200 "$S.tmp" | grep -q '"message"'; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
```

It contains, and you must follow, all of these: the shared helper fetches (push_artifact.sh,
verify_delivery.sh, skip_marker.sh, check_reply.py), the STATUS CONTRACT, the ARTIFACT LAYOUT,
the CONVERSATION TITLE rules, the runtime data-source contract and the `## DELIVERY` reply
format - including the reply check (`check_reply.py`) that runs before the reply is sent.

## THE INPUTS — what this routine reads

The outputs repo is `karizaco/minimax-cloud-outputs`, branch `main`. Read it with the contents
API (authoritative, not CDN-cached) or with a shallow clone; do not guess a path.

For `DATE` = the `fire-date:` printed by the window check:

| File | What it is |
|---|---|
| `derived/DATE/today.md` | the fleet board for the session: every routine's state, what changed since yesterday, and the links. **This is the digest's spine.** |
| `derived/DATE/exceptions.md` | the day's exceptions: late fires, degraded artifacts, status disagreements, cross-routine conflicts |
| `derived/scorecard.md` | are the routines' calls holding up, across sessions |
| `derived/run-ledger.md` | who delivered, and when |

If `derived/DATE/today.md` is missing, or its `**Built:**` stamp is not today, the board is
STALE: say so in the reply, and fall back to the day's own artifacts - list the repo tree for
`DATE`, read each artifact's scan line (the first `**OK · ...**` / `**DEGRADED n · ...**` line
after its H1) and build the fleet table from those. Do not publish a board you did not read.

## OUTPUT

Write ONE artifact: `daily-digest/DATE.md` in the outputs repo, branch `main`. Nothing else.

It is a condensation, not a copy. Structure:

```
---
date: DATE
cron: 93-daily-desk-digest
contract: daily-digest-v1
fire_time_et: 23:20
source: derived/DATE/today.md + derived/DATE/exceptions.md
---

# Daily desk digest - DATE

**{SCAN LINE}**

## The day in one paragraph
## Fleet state            (a table: slot, routine, state, one-line note)
## What the routines found   (the cross-cutting findings, with the routine that found each)
## Exceptions               (late / degraded / missing / conflicting - link to exceptions.md)
## Where to read more        (the day's artifacts, by phase)
```

Rules:
- Every number and every name in the artifact MUST come from a file you read. Copy, never
  re-derive. If two routines disagree, say they disagree and point at both.
- The scan line is the FIRST line after the H1, and its state must match what the board says:
  `**OK · daily desk digest · {caveat}**` or `**DEGRADED {n} · daily desk digest · {caveat}**`,
  where `n` is the number of degraded inputs you actually hit (a missing board, a stale board).
- `degraded_sources:` in the front matter is that same count, and the reply's `errors:` line
  MUST equal it (the `## DELIVERY` block says so; the reply check enforces it).
- This artifact is for a human who will not read twenty others. Keep it short: one table, the
  findings that more than one routine saw, the exceptions, the links. The detail stays in the
  other artifacts - link, do not paste.

## DELIVERY

Follow the `## DELIVERY` block in the shared instructions for the reply format and for the
push. Push with `push_artifact.sh`:

```bash
sh /workspace/push_artifact.sh --out daily-digest --add daily-digest/$DATE.md \
   --branch main --nn 93
```

then verify with `verify_delivery.sh` and report the result in the push line. The push line
carries the delivery latency the way the shared block requires. If the push fails, write the
artifact to the session sandbox and reply with its path; retry once at most.

The reply is the digest itself, in the shared `## DELIVERY` shape: the scan line, a two-sentence
opener, the day's findings as bullets, the exceptions, and where to read more. Then run
`check_reply.py` and post what it leaves in `/workspace/_reply.md`.