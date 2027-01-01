# Cloud Mavis cron: daily-desk-digest (cron #93)

You are running as a Cloud Mavis cron. No local filesystem, no PowerShell, no Windows paths.
Output directory on this sandbox: `/workspace/` (Linux-style paths only; if /workspace/ does not exist, run `mkdir -p /workspace` first).

**What this routine is for.** The fleet runs ~29 routines on a trading day and every one of them
opens its own conversation. This routine is the ONE thread a human has to read: it condenses the
day's board into a single message. It publishes no new market data, computes no numbers and changes
no other routine's artifact. It READS what the fleet already produced and says what happened. If it
cannot find the day's board, it says so - it never invents a board.

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation — one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] 23:20 · 93-daily-desk-digest`.
   The time is THIS routine's scheduled fire time in ET (23:20); it is part of the title so the conversation list sorts by the clock, not by routine number.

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
invocation is spent discovering it. The in-prompt weekend branch below is a belt-and-braces guard
and is what still handles US market holidays, which no cron expression can express.

## WINDOW CHECK (RUN FIRST, BEFORE FETCHING THE PROCEDURE)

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

If the script exits non-zero, the fire is OUT OF WINDOW: do not fetch the procedure, do not write
an artifact, do not push. The skip marker it wrote IS the audit trail for this run.

**Reply format for an out-of-window skip.** The `## DELIVERY` block expects a push line and an
errors line; a skipped fire has neither an artifact nor an error. Reply with these lines and
nothing else:

```
out-of-window: <reason printed by the script>
file: no artifact (window check declined this fire - daily-digest/$DATE.md is intentionally absent)
push: marker pushed (refs/skipped-markers/$FIRE_DATE_SKIPPED_daily_desk_digest.md) | marker push FAILED | marker push skipped (push script unavailable)
errors: 0
```

## PROCEDURE (FETCH ONCE)

The procedure body lives in ONE shared file, not in this prompt. Fetch it and follow it in full:

```bash
# Fetch FOUR sources and take the one carrying the DAILY_DIGEST_PROCEDURE_V1 marker.
# The CONTENTS API is authoritative and is NOT CDN-cached; the two CDNs cache `main`
# independently. The git-blob API is the tip of `main`, so its version is never older.
rm -f /tmp/dd_a.md /tmp/dd_b.md /tmp/dd_c.md /tmp/dd_d.md
DD_SHA=$(curl -sL --max-time 30 -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/daily-digest.md?ref=main" 2>/dev/null \
  | python3 -c "import json,sys; print(json.load(sys.stdin).get('sha',''))" 2>/dev/null)
if [ -n "$DD_SHA" ]; then
  curl -sL --max-time 30 -H "Accept: application/vnd.github+json" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" \
    "https://api.github.com/repos/karizaco/maxhermes-migration/git/blobs/$DD_SHA" 2>/dev/null \
    | python3 -c "import json,sys,base64; sys.stdout.write(base64.b64decode(json.load(sys.stdin)['content']).decode('utf-8','replace'))" \
    > /tmp/dd_d.md 2>/dev/null
fi
curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  -o /tmp/dd_c.md \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/daily-digest.md?ref=main" 2>/dev/null
curl -sL --max-time 30 -o /tmp/dd_a.md \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/daily-digest.md" 2>/dev/null
curl -sL --max-time 30 -o /tmp/dd_b.md \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/daily-digest.md" 2>/dev/null
python3 - <<'PYEOF'
import re
best = None
for f in ("/tmp/dd_d.md", "/tmp/dd_c.md", "/tmp/dd_a.md", "/tmp/dd_b.md"):
    try:
        t = open(f, encoding="utf-8", errors="replace").read()
    except OSError:
        continue
    if "DAILY_DIGEST_PROCEDURE_V1" in t:
        best = t
        break
if best:
    open("/workspace/daily-digest-procedure.md", "w", encoding="utf-8").write(best)
    print("procedure: fetched (%d bytes)" % len(best))
else:
    print("procedure: FETCH FAILED")
PYEOF
```

If the procedure fetch fails, do NOT improvise the procedure from memory: write a stub artifact with
`_source=procedure_fetch_failed` and reply with the failure.

## SHARED INSTRUCTIONS (fetch once — these rules apply to every routine)

The fleet-wide instructions live in ONE file, not in every prompt. Fetch it in the same first
step as the procedure, then follow it in full:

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
CONVERSATION TITLE rules, the runtime data-source contract and the `## DELIVERY` reply format —
including the reply check (`check_reply.py`) that runs before the reply is sent.

## DELIVERY

Follow the `## DELIVERY` block in the shared instructions for the reply format and for the push.
The procedure file carries the push command; the artifact is `daily-digest/$DATE.md` and it is
pushed with `--out daily-digest --nn 93`.

The reply is the digest itself, in the shared `## DELIVERY` shape: the scan line, a two-sentence
opener, the day's findings as bullets, the exceptions, and where to read more. Then run
`check_reply.py` and post what it leaves in `/workspace/_reply.md`.