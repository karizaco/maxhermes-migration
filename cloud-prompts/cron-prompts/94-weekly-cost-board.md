# Cloud Mavis cron: weekly-cost-board (cron #94)

You are running as a Cloud Mavis cron. No local filesystem, no PowerShell, no Windows paths.
Output directory on this sandbox: `/workspace/` (Linux-style paths only; if /workspace/ does not exist, run `mkdir -p /workspace` first).

**What this routine is for.** It publishes what the fleet COST last week, per routine. Nothing in
the fleet measures this: the run record carries twenty keys and none of them is tokens or turns,
so the only way to learn that one routine spent 46.3M tokens while its neighbour spent 1.4M was to
read the transcripts by hand. It publishes no market data and computes no market number - it reads
the fleet's own sessions and reports the cost of the work.

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation — one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] 06:00 · 94-weekly-cost-board`.
3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

## SCHEDULE

Deployed schedule: `0 6 * * 1` America/New_York — Monday 06:00 ET, the first hour of a new week,
covering the five SESSION days that just ended. It fires before the Monday morning cluster, so the
week's cost is on the desk before the week spends anything.

## WINDOW CHECK (RUN FIRST, BEFORE FETCHING THE PROCEDURE)

The gate below is the ONE shared implementation for the whole fleet - fetch it and run it.

**Resolve the fire's scheduled instant FIRST, then judge the gate against it - never against the
wall clock.** The platform resumes a crashed cron conversation IN PLACE, hours or days later, so
on a replay "now" names the resume day, not the fire day.

```
mcp_invoke  tool_name=session_get  arguments={"session_id":"me"}
```

Take `session.created_at` (epoch milliseconds) and pass it as `--scheduled-at-ms`.

```bash
S=/workspace/window_check.sh
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/window_check.sh?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/window_check.sh" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/window_check.sh" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$S.tmp" "$U" 2>/dev/null
  if head -1 "$S.tmp" 2>/dev/null | grep -q '^#!' && grep -q 'WINDOW_CHECK_V3' "$S.tmp" 2>/dev/null; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
if [ ! -s "$S" ] || ! grep -q 'WINDOW_CHECK_V3' "$S" 2>/dev/null; then
  echo "window-check: UNAVAILABLE (no version of the shared script with the replay-aware gate)"
  echo "no artifact; no push"
  exit 1
fi

# SCHEDULED_AT_MS = session.created_at from the session_get call above (epoch ms).
#
# --holidays "" ON PURPOSE: this board is about a week that is already OVER, so a market
# holiday on Monday must not skip it. With an empty holiday list the gate still checks the
# replay-safe fire date and the slot state, and nothing else.
sh "$S" --scheduled-at-ms "$SCHEDULED_AT_MS" \
   --holidays "" \
   --out cost --name weekly_cost_board \
   --label "Cron #94 weekly-cost-board" \
   --nn 94
```

If the script exits non-zero, the fire is out of window: do not fetch the procedure, do not write
an artifact, do not push. The skip marker it wrote IS the audit trail for this run.

**Reply format for an out-of-window skip:**

```
out-of-window: <reason printed by the script>
file: no artifact (window check declined this fire - cost/<week>.md is intentionally absent)
push: marker pushed (refs/skipped-markers/$FIRE_DATE_SKIPPED_weekly_cost_board.md) | marker push FAILED | marker push skipped (push script unavailable)
errors: 0
```

## PROCEDURE (FETCH ONCE)

The procedure body lives in ONE shared file, not in this prompt. Fetch it and follow it in full:

```bash
rm -f /tmp/wcb_a.md /tmp/wcb_b.md /tmp/wcb_c.md /tmp/wcb_d.md
WCB_SHA=$(curl -sL --max-time 30 -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/weekly-cost-board.md?ref=main" 2>/dev/null \
  | python3 -c "import json,sys; print(json.load(sys.stdin).get('sha',''))" 2>/dev/null)
if [ -n "$WCB_SHA" ]; then
  curl -sL --max-time 30 -H "Accept: application/vnd.github+json" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" \
    "https://api.github.com/repos/karizaco/maxhermes-migration/git/blobs/$WCB_SHA" 2>/dev/null \
    | python3 -c "import json,sys,base64; sys.stdout.write(base64.b64decode(json.load(sys.stdin)['content']).decode('utf-8','replace'))" \
    > /tmp/wcb_d.md 2>/dev/null
fi
curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  -o /tmp/wcb_c.md \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/weekly-cost-board.md?ref=main" 2>/dev/null
curl -sL --max-time 30 -o /tmp/wcb_a.md \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/weekly-cost-board.md" 2>/dev/null
curl -sL --max-time 30 -o /tmp/wcb_b.md \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/weekly-cost-board.md" 2>/dev/null
python3 - <<'PYEOF'
for f in ("/tmp/wcb_d.md", "/tmp/wcb_c.md", "/tmp/wcb_a.md", "/tmp/wcb_b.md"):
    try:
        t = open(f, encoding="utf-8", errors="replace").read()
    except OSError:
        continue
    if "WEEKLY_COST_BOARD_V1" in t:
        open("/workspace/weekly-cost-board-procedure.md", "w", encoding="utf-8").write(t)
        print("procedure: fetched (%d bytes)" % len(t))
        break
else:
    print("procedure: FETCH FAILED")
PYEOF
```

If the procedure fetch fails, do NOT improvise the procedure from memory: write a stub artifact
with `_source=procedure_fetch_failed` and reply with the failure.

## SHARED INSTRUCTIONS (fetch once — these rules apply to every routine)

The fleet-wide instructions live in ONE file, not in every prompt. Fetch it in the same first step
as the procedure, then follow it in full:

```bash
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
verify_delivery.sh, skip_marker.sh, check_reply.py), the STATUS CONTRACT, the ARTIFACT LAYOUT, the
CONVERSATION TITLE rules and the `## DELIVERY` reply format — including the reply check
(`check_reply.py`) that runs before the reply is sent.

## DELIVERY

Follow the `## DELIVERY` block in the shared instructions for the reply format and for the push.
The procedure file carries the push command; the artifacts are `cost/<week>.md` and
`cost/<week>.csv`, pushed with `--out cost --nn 94`.

The reply is the board's summary: the scan line, the week's total, the five costliest routines,
the repairs count, and the link. Then run `check_reply.py` and post what it leaves in
`/workspace/_reply.md`.
