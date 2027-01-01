# Cloud Mavis cron: us-stocks-in-play (cron #17)

You are running as a Cloud Mavis cron. No local filesystem, no PowerShell, no Windows paths.
Output directory on this sandbox: `/workspace/` (Linux-style paths only; if /workspace/ does not exist, run `mkdir -p /workspace` first).

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation — one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve the FIRE INSTANT first — it gives both the date and the slot (see `## SLOT`).
   `session_get` → `session.created_at` (epoch ms) → convert to US/Eastern.
2. Build the title: `[<DD-MM>] <HH:MM> · 17-us-stocks-in-play-<slot>`. The **slot is part of the
   title** — this task fires twice a day, and two conversations with the same title are
   indistinguishable. The time is the SLOT's fire time in ET: `09:50` for the `open` slot,
   `15:50` for the `preclose` slot; it is part of the title so the conversation list sorts by
   the clock, not by routine number.
   Example: `[31-10] 15:50 · 17-us-stocks-in-play-preclose`, `[31-10] 09:50 · 17-us-stocks-in-play-open`.
3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

## SCHEDULE
- Original local schedule: intraday
- Deployed schedule: `50 9,15 * * 1-5` America/New_York — **09:50 ET and 15:50 ET**, Mon-Fri only.
  **This is ONE task with TWO fires a day.** The fire instant tells you which slot you are.
- The day-of-week field is set in the SCHEDULER, so this routine does not fire at all on
  weekends: no agent invocation is spent discovering it is a weekend, and no weekend SKIPPED
  file is written. The WINDOW CHECK below keeps the one guard a cron expression cannot
  express — the market-holiday list.

## SLOT (resolve this BEFORE anything else — the slot decides the floors, the path and the label)

Resolve the fire instant with ONE call, no cron_read needed:

```
mcp_invoke  tool_name=session_get  arguments={"session_id":"me"}
```

Take `session.created_at` (epoch milliseconds) and convert it to US/Eastern. **Never use the wall
clock** — the platform resumes a crashed cron conversation IN PLACE, hours or days later, so on a
replay "now" names the resume day, not the fire day.

| Fire instant, US/Eastern | Slot | Artifact path in `us-stocks-in-play/` |
|---|---|---|
| **09:50 ET** | `open` | `<date>-open.md` |
| **15:50 ET** | `preclose` | `<date>.md` |

Set `SLOT` to `open` or `preclose` and use it everywhere below: the artifact path, the push
`--add`, the skip-marker name, the fuel-log `slot` field, the conversation title and the audit
line. **The two slots are different screens** — the `open` slot uses the ~$0.5–1m session-$volume
floor and the `pace` measure instead of `RVol`; the skill spec's "The `open` slot (09:50 ET)"
section has both, with the measured constants.

## WINDOW CHECK (RUN FIRST, BEFORE FETCHING THE SKILL)

The scheduler owns the day-of-week and the hour, so this block exists for ONE reason: a cron
expression cannot express a **market holiday**, and the scheduler fires Mon-Fri *including* them.
On a holiday the market is closed and there is nothing to report.

The gate below is the ONE shared implementation for the whole fleet - fetch it and run it.
Do not inline a holiday list here: a hand-typed copy is how 21 prompts drifted into
21 different versions of the same check.

**Resolve the fire's scheduled instant FIRST, then judge the gate against it - never against
the wall clock.** The platform resumes a crashed cron conversation IN PLACE, hours or days
later, so on a replay "now" names the resume day, not the fire day. Judging by the wall clock
both skips real briefs (a Friday fire replayed on a Saturday) and publishes briefs for a
closed market (a holiday fire replayed on a trading day).

Resolve it with ONE call, no cron_read needed:

```
mcp_invoke  tool_name=session_get  arguments={"session_id":"me"}
```

Take `session.created_at` (epoch milliseconds). That is the instant the platform dispatched
THIS fire, and a later resume does not change it - so it identifies the original fire even
when the work happens hours later. Pass it as `--scheduled-at-ms`. The script prints
`fire-date:` - use THAT for the artifact path in `## OUTPUT`, so the gate and the artifact
can never disagree about which day they belong to.

```bash
# --- fetch the ONE shared window check (run-time fetch: fixes land with no redeploy) ---
# The CAPABILITY check below is mandatory, not decoration. An OLDER copy of this script is
# still published, and it silently IGNORES unknown flags - so without the check you would
# run a gate that never fires, and a holiday fire would publish a brief for a closed
# market. The CDNs also cache independently, so one of them can serve stale bytes for
# hours. The contents API is authoritative and is not CDN-cached, so it is tried FIRST.
S=/workspace/window_check.sh
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/window_check.sh?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/window_check.sh" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/window_check.sh" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$S.tmp" "$U" 2>/dev/null
  # A 404 page is a non-empty body that is NOT a script, and an older script silently
  # ignores the flags below. Require BOTH: a real script AND the capability marker.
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
# $SLOT is open or preclose (see `## SLOT`). The skip marker is slot-qualified: a holiday
# fire writes ONE marker for the slot that fired, and the two slots must not collide.
sh "$S" --scheduled-at-ms "$SCHEDULED_AT_MS" \
   --out us-stocks-in-play --name "us_stocks_in_play_$SLOT" \
   --label "Cron #17 us-stocks-in-play ($SLOT)" \
   --nn 17
```

If the script exits non-zero, the fire is OUT OF WINDOW: do not fetch the skill, do not write
an artifact, do not push. The skip marker it wrote IS the audit trail for this run.

**Reply format for an out-of-window skip.** The `## DELIVERY` block expects a push line and
an errors line; a skipped fire has neither an artifact nor an error. Reply with these lines
and nothing else - do not narrate the tool calls and do not write an artifact:

```
out-of-window: <reason printed by the script>
file: no artifact (window check declined this fire - us-stocks-in-play/$DATE${SLOT_SUFFIX}.md is intentionally absent)
push: marker pushed (refs/skipped-markers/$FIRE_DATE_SKIPPED_us_stocks_in_play_$SLOT.md) | marker push FAILED | marker push skipped (push script unavailable)
errors: 0
```

where `$SLOT_SUFFIX` is `-open` for the open slot and empty for the preclose slot.

## SKILL SPEC (FETCH ONCE)
The skill's procedure body lives here:
  https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/skills/us-stocks-in-play/SKILL.md?ref=main

**FIRST tool call:** `curl -sL -H "Accept: application/vnd.github.raw" -H "Authorization: Bearer ${GITHUB_TOKEN}" "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/skills/us-stocks-in-play/SKILL.md?ref=main"` (or `web_fetch` if available). Read the procedure in full. Do NOT skip this step.
Then follow the procedure verbatim, with these Cloud adaptations below.


## SHARED INSTRUCTIONS (fetch once — these rules apply to every routine)

The fleet-wide instructions live in ONE file, not in every prompt. Fetch it in the same first
step as the skill spec below, then follow it in full:

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
# --- fetch cloud-prompts/_shared/PROMPT-BLOCKS.md ---
# The CONTENTS API is authoritative and is NOT CDN-cached. The two CDNs cache `main`
# independently: measured 2026-11-04, raw.githubusercontent served a STALE blob for >17
# minutes after a push while jsDelivr was fresh. The OLD `[ -s file ] || curl` loop could
# NEVER reach its fallback - the first successful download satisfied the guard, so the
# second URL was DEAD CODE. Now all three are tried, and a 404 body (non-empty JSON) is
# rejected on its BODY, not on its byte count.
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

It contains, and you must follow, all of these:

- `## MCP TOOLS AVAILABLE` — what actually exists in this runtime (the `mcp__*` names do NOT).
- `## RUNTIME DATA-SOURCE CONTRACT` — the source ladder (bridge `market-recap` → TradingView →
  Yahoo → Nasdaq/SEC/CoinGecko/Frankfurter/Treasury), the per-egress Yahoo caveat, and the
  "a 429 is a rate limit, not an absence" rule.
- `### MCP AVAILABILITY PROBE` — the one-call catalog probe and its four possible states.
- `### PRIMARY SOURCE` — the MCP-over-HTTP bridge: how to fetch it, how to call it, what
  `--list-packs` does and does not tell you.
- `### Rules` — the seven standing rules (rate limit vs missing, check the BODY not the status,
  never fabricate, no-data vs no-source, source health, partial data beats no data, one number per
  field one source per field).
- `## ZERO-FALLBACK POLICY`, `## HELPER SCRIPTS (PYTHON)`, `## AUDIT LOG` — how to handle a
  broken source, why the local Windows helpers do not exist, and why there is no audit log.
- `## DELIVERY` — the reply format your final chat message must use.

**THE REPLY IS TOAST-SIZED, AND THE SKILL SPEC SAYS SO.** The shared block's "top ~8 per
tier" reading is a FLOOR on attention, not a quota: for this routine it would put ~30 names
in a reply the client cannot surface. The skill spec's `## Chat reply — TOAST-SIZED` section
is the binding rule for this routine — **at most 8 NAMES in the whole Signal block, the whole
reply ≤ 25 lines**, one clause per name, the artifact carrying the rest. Fetch the skill spec
FIRST (it is a required first tool call anyway) and follow that section exactly.

**If that fetch fails**, write a stub artifact with `_source=prompt_blocks_fetch_failed` and reply
with the failure. Do NOT improvise the source ladder, the fallback chain or the reply format from
memory — those are what keep a degraded run honest.


## PRE-OPEN FEED AND GAP PROVENANCE (run before tiering)

This routine fires twice a day, so by default it sees only where a stock **IS**. "In play" is a
claim about the **journey** — a name that gapped +12% on an FDA nod at 09:12 and now trades +2%
looks identical to one that never moved. The skill requires the gap annex to separate a gap that
**held** from one that faded; this is how you compute it. **The window depends on the slot**: at
the `preclose` slot it is the full session (held into the bell vs faded); at the `open` slot it
is only the first ~20 minutes (held so far vs faded), and the artifact must say which.

```bash
# --- fetch cloud-prompts/_shared/preopen_feed.py ---
# The CONTENTS API is authoritative and is NOT CDN-cached. The two CDNs cache `main`
# independently: measured 2026-11-04, raw.githubusercontent served a STALE blob for >17
# minutes after a push while jsDelivr was fresh. The OLD `[ -s file ] || curl` loop could
# NEVER reach its fallback - the first successful download satisfied the guard, so the
# second URL was DEAD CODE. Now all three are tried, and a 404 body (non-empty JSON) is
# rejected on its BODY, not on its byte count.
S=/workspace/preopen_feed.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/preopen_feed.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/preopen_feed.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/preopen_feed.py" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$S.tmp" "$U" 2>/dev/null
  if [ -s "$S.tmp" ] && ! head -c 200 "$S.tmp" | grep -q '"message"'; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
P=/workspace/preopen_feed.py
DATE=$(TZ=America/New_York date +%Y-%m-%d)
python3 "$P" merge --date "$DATE" --symbols "<A,B,C — your candidate set>"
```

Output per name: `premarket % / 09:30 % / 10:00 % / 12:00 % / now %`, a **verdict**
(`reverse` | `faded` | `held` | `no_move`), and — when a catalyst feed exists — the **reason**
and the **timestamp** it broke.

- The **catalyst feed is optional**; the path and the verdict still come from 5-minute bars.
  Never block the digest on the feed, and never invent a path.
- Feed prices are never trusted: >2pp disagreement ⇒ `unverified`. Report as unconfirmed or drop.
- If the tool cannot run, record `gap provenance unavailable` in Source health and continue.

## OUTPUT
Write the artifact to the **slot-qualified** path:

| Slot | Path |
|---|---|
| `preclose` | `/workspace/us-stocks-in-play/{date}.md` |
| `open` | `/workspace/us-stocks-in-play/{date}-open.md` |

**The `open` slot MUST write `{date}-open.md` and MUST NOT write `{date}.md`** — that is the
preclose board's path, and writing there destroys the previous day's preclose chain and collides
with the other fire.

The `{date}` placeholder is the fire's **scheduled** date in US/Eastern, `YYYY-MM-DD`. Resolve it
from the FIRE INSTANT (`session.created_at`, see `## SLOT`), not from `date` at execution time. If
they differ, this is a **delayed replay**: rebuild for the scheduled date, do NOT write a SKIPPED
marker, and say in the artifact that it is a reconstruction produced late.
A replay is normal, not an error.
(Literal text "{date}" in this template — replace it with the actual date.)

If the skill produces multiple outputs (e.g. .md + .csv, or per-region files), write all of them in the same `/workspace/us-stocks-in-play/` subdirectory, with `{date}` as part of each filename.

## GIT PUSH (OPTIONAL)

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
for U in "$B/push_artifact.sh" "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/push_artifact.sh"; do
  [ -s /workspace/push_artifact.sh ] || curl -sL -o /workspace/push_artifact.sh "$U"
done
sh /workspace/push_artifact.sh --out us-stocks-in-play --add us-stocks-in-play/$ARTIFACT_NAME --branch main
sh /workspace/verify_delivery.sh --path us-stocks-in-play/$ARTIFACT_NAME --branch main
```

where `$ARTIFACT_NAME` is `<date>-open.md` for the open slot and `<date>.md` for the preclose slot.

**Do NOT pass `--msg`.** The default commit subject is derived from the artifact path and is
`cron 17 us-stocks-in-play <date>` for BOTH slots, which is what cron #90's near-miss triage
greps for (`grep -E "^[0-9a-f]+ cron (#)?17 "`). A custom subject would break the triage that
distinguishes "the routine ran and wrote a different path" from "the routine never ran".

**If the push script cannot be fetched**, use the inline fallback in
`cloud-prompts/_shared/push_artifact.sh` — but never `git add -A`, and never
`git push … | head -3` (that returns head's exit status and reports a rejected push as success).

## DELIVERY VERIFICATION (MANDATORY - do this after the push block)

The push above already verifies its own delivery: `push_artifact.sh` calls `verify_delivery.sh`
and only reports `push: ok` when the path is present on the remote branch.
Run it again if you need to re-check:

```bash
sh /workspace/verify_delivery.sh --path us-stocks-in-play/$ARTIFACT_NAME --branch main
```

A `git push` that exits 0 is **not** proof of delivery — a push piped into `head` returns head's
exit status (always 0) and reports a rejected push as a success. That is why the delivery check
exists, and why the push script must never be run with `git push … | head -3`.

## CRITICAL REMINDERS
1. Skill URL above MUST be fetched first. If the fetch fails, write a stub artifact with `_source=skill_fetch_failed` and reply with the failure. Do NOT improvise the procedure from memory.
2. Use ONLY the tools named in the RUNTIME DATA-SOURCE CONTRACT above (`web_search`, `web_fetch`,
   `bash`, the MCP-over-HTTP bridge, `connector__github__*` for repo writes, and the shared
   `preopen_feed.py` helper). Do NOT call the
   `mcp__*` tools — they are not registered in this runtime — and do not invent tool names.
3. The cron session is fresh each time — there is no shared state. Treat every artifact as ephemeral unless pushed.
4. **The fuel-log line carries the slot.** Append one line to `us-stocks-in-play/logs.jsonl` per
   fire (fetch the existing file first, then append — never overwrite). Its `slot` field is `open`
   or `preclose`, its `artifact` field is the slot-qualified path, and its `name` stays
   `us stocks in play preclose`/`open` so the series stays queryable. Two fires a day means TWO
   lines a day — one per slot — and they must not be confused with each other.
   **One line per FIRE.** If you republish or CORRECT an EARLIER board, do NOT append a fuel-log
   line for it — the log records fires, not republications, and a correction line creates a
   duplicate `(date, slot)` pair (measured 2026-11-15: a correction session appended three, and
   the log carried three duplicates for fires that had already logged themselves).
5. **Never write the open board to `{date}.md`, and never write the preclose board to
   `{date}-open.md`.** The two slots share one task and one output directory.
6. If the cron fires outside its intended window (a US market holiday — the scheduler owns the day-of-week, so a weekend fire cannot happen), exit cleanly with "out-of-window: <reason>". Do NOT run a degraded version.

================================================================
END OF CRON PROMPT
================================================================