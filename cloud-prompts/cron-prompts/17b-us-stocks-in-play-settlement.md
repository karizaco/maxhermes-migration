# Cloud Mavis cron: us-stocks-in-play-settlement (cron #17b)

You are running as a Cloud Mavis cron. No local filesystem, no PowerShell, no Windows paths.
Output directory on this sandbox: `/workspace/` (Linux-style paths only; if /workspace/ does not exist, run `mkdir -p /workspace` first).

## WHAT THIS SLOT IS

The 15:50 pre-close board (`cron #17`) publishes the session's **close**, which is settled, and its
session **volume**, which is **not**. Yahoo's daily bar read at ~16:02 ET is still consolidating:

    Yahoo @16:02 volume / settled volume    median 0.964    p10 0.796    worst 0.061

Because `RVol` divides that volume by a fixed denominator, the understated numerator understates
RVol. Measured on the 2026-12-02 board: **72 of 772 published names changed tier** on the settled
volume - 71 Tier B -> TECH_WATCH (published as "below-normal volume" when they were at or above
normal volume) and 1 Soft-A -> Tier A - and the front-matter counts moved with them
(Tier B 441 -> 370, TECH_WATCH 281 -> 352, Tier A 17 -> 18).

**The pre-close slot cannot wait for the auction to consolidate.** The closing print lands at
16:00 but the volume keeps changing for roughly an hour afterwards (measured 2026-11-18: the
daily bar's volume was still changing at 22:00Z = 17:00 ET, 52 minutes after the bell), and the
session's own `polygon-io grouped_daily` bar is not published upstream at that hour either
(probed across a 52-minute window on 2026-11-18: it never arrived; the same request succeeds the
next morning).

**So the settled volume arrives AFTER the board, and this slot is the correction.** It re-reads
the settled session volume and publishes what changed.

**This slot does NOT overwrite the 15:50 board.** The pre-close board is what the reader acted
on at 16:05; its chain must stay intact. This slot publishes its own artifact,
`us-stocks-in-play/<date>-settled.md`.

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation - one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve the FIRE INSTANT first - it gives both the date and the slot (see `## SLOT`).
   `session_get` -> `session.created_at` (epoch ms) -> convert to US/Eastern.
2. Build the title: `[<DD-MM>] 17:10 · 17b-us-stocks-in-play-settled`. The slot is part of the title -
   this task fires once a day, but the family has three boards and the title must be scannable.
   The time is THIS routine's scheduled fire time in ET (17:10); it is part of the title so the conversation list sorts by the clock, not by routine number.

3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

## SCHEDULE
- Deployed schedule: `10 17 * * 1-5` America/New_York - **17:10 ET**, Mon-Fri only.
- The hour is the whole point: it is after the measured consolidation window (the last
  observed change on 2026-11-18 was 17:00 ET) and it does not collide with cron #16 (16:35 ET)
  or cron #23 (22:30 ET).

## SLOT (resolve this BEFORE anything else)

Resolve the fire instant with ONE call, no cron_read needed:

```
mcp_invoke  tool_name=session_get  arguments={"session_id":"me"}
```

Take `session.created_at` (epoch milliseconds) and convert it to US/Eastern. **Never use the
wall clock** - the platform resumes a crashed cron conversation IN PLACE, hours or days later,
so on a replay "now" names the resume day, not the fire day.

| Fire instant, US/Eastern | Slot | Artifact path in `us-stocks-in-play/` |
|---|---|---|
| **17:10 ET** | `settled` | `<date>-settled.md` |

**The settle date is the SESSION date, not the fire date.** This slot settles the session the
15:50 board published. On a normal weekday that is the same day. Resolve it from the fire
instant, and if the fire instant's date differs from the session the 15:50 board covered (a
delayed replay), settle the session **the 15:50 board published** - read the board's own date
from its front matter, not from the clock.

## WINDOW CHECK (RUN FIRST, BEFORE FETCHING THE ENGINE)

The scheduler owns the day-of-week, so this block exists for one reason: a cron expression
cannot express a **market holiday**, and the scheduler fires Mon-Fri *including* them.

**Resolve the fire's scheduled instant FIRST, then judge the gate against it - never against the
wall clock.** The platform resumes a crashed cron conversation IN PLACE, hours or days later, so
on a replay "now" names the resume day, not the fire day. Judging by the wall clock both skips
real briefs (a Friday fire replayed on a Saturday) and publishes briefs for a closed market (a
holiday fire replayed on a trading day).

The gate below is the ONE shared implementation for the whole fleet - fetch it and run it.
Do not inline a holiday list here: a hand-typed copy is how 21 prompts drifted into
21 different versions of the same check.

```
mcp_invoke  tool_name=session_get  arguments={"session_id":"me"}
```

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
sh "$S" --scheduled-at-ms "$SCHEDULED_AT_MS" \
   --out us-stocks-in-play --name "us_stocks_in_play_settled" \
   --label "Cron #17b us-stocks-in-play-settlement" \
   --nn 17b
```

If the script exits non-zero, the fire is OUT OF WINDOW: do not fetch the engine, do not write an
artifact, do not push. The skip marker it wrote IS the audit trail for this run.

**Reply format for an out-of-window skip:**

```
out-of-window: <reason printed by the script>
file: no artifact (window check declined this fire - us-stocks-in-play/<DATE>-settled.md is intentionally absent)
push: marker pushed (refs/skipped-markers/<FIRE_DATE_SKIPPED_us_stocks_in_play_settled.md) | marker push FAILED | marker push skipped (push script unavailable)
errors: 0
```

## STEP 2 - FETCH THE ENGINE AND THE PRE-CLOSE BOARD

The engine is fetched at RUN time, so a fix lands on the next fire with no redeploy. It needs
**both** markers: the settlement engine AND the pre-close engine it imports.

```bash
cd /workspace
mkdir -p tools
fetch_settlement_engine() {
  local out="$1"
  for U in \
    "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/preclose_settled.py?ref=main" \
    "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/preclose_settled.py" \
    "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/preclose_settled.py" ; do
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$out.tmp" "$U" 2>/dev/null
    if [ -s "$out.tmp" ] && ! head -c 200 "$out.tmp" | grep -q '"message"' \
       && grep -q "PRECLOSE_SETTLED_V1" "$out.tmp" 2>/dev/null; then
      mv -f "$out.tmp" "$out"; echo "fetched $out (PRECLOSE_SETTLED_V1)"; return 0
    fi
    rm -f "$out.tmp"
  done
  echo "FETCH FAILED: $out (PRECLOSE_SETTLED_V1)"; return 1
}

fetch_preclose_engine() {
  local out="$1"
  for U in \
    "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/preclose_1550_pull.py?ref=main" \
    "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/preclose_1550_pull.py" \
    "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/preclose_1550_pull.py" ; do
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$out.tmp" "$U" 2>/dev/null
    if [ -s "$out.tmp" ] && ! head -c 200 "$out.tmp" | grep -q '"message"' \
       && grep -q "PRECLOSE_1550_PULL_V1" "$out.tmp" 2>/dev/null; then
      mv -f "$out.tmp" "$out"; echo "fetched $out (PRECLOSE_1550_PULL_V1)"; return 0
    fi
    rm -f "$out.tmp"
  done
  echo "FETCH FAILED: $out (PRECLOSE_1550_PULL_V1)"; return 1
}

# The engine URLs above name the paths LITERALLY. The schedule-drift guard reads the
# run-time spec out of the DEPLOYED prompt's URLs, so a path hidden behind a shell
# variable reads as no spec at all - which is how a routine ends up with no spec
# contract and no drift check. The settlement engine is fetched FIRST so it is the
# spec the guard picks.
fetch_settlement_engine /workspace/tools/preclose_settled.py || {
  echo "engine UNAVAILABLE - do NOT improvise the correction; say so and stop"; exit 1; }
fetch_preclose_engine /workspace/tools/preclose_1550_pull.py || {
  echo "engine UNAVAILABLE - do NOT improvise the correction; say so and stop"; exit 1; }
python3 /workspace/tools/preclose_settled.py selftest
```

**The pre-close board is the INPUT.** Fetch the 15:50 board and its candidates CSV from the
outputs repo (`karizaco/minimax-cloud-outputs`, branch `main`):

- `us-stocks-in-play/<date>.md` - the board, for its published counts and its AT-GATE list;
- `us-stocks-in-play/<date>-candidates.csv` - every published name with its tier, `RVol`,
  session volume and average volume.

**If the pre-close board is missing, this slot has nothing to correct.** Say so in the reply,
write no artifact, and report `errors: 1`.

## STEP 3 - SETTLE THE SESSION VOLUME

```bash
python3 /workspace/tools/preclose_settled.py settle \
  --board-csv /workspace/us-stocks-in-play/<date>-candidates.csv \
  --date <date> --prior <prior-date> \
  --out /workspace/settled_<date>
```

It re-pulls each published name's daily bar (the same Yahoo endpoint, read now that the
auction has consolidated), recomputes the session volume, `RVol` and the tier, and prints the
settled counts and the names whose tier changed.

**A T+1 re-pull of the same endpoint returns the settled number** - measured 2026-12-02, the
ratio to the polygon settled volume was 1.0000 on every tail name checked (PBT, GEO, TRP, BMO,
CRL, LII, RNG, TDS). The data was never wrong; the READ TIMING was.

**The catalysts are read from the pre-close board, not re-researched.** The tier rule needs to
know whether a name carried an issuer event, and the 15:50 board already established that. Do
**not** run web searches in this slot and do **not** rewrite the catalyst file.

## STEP 4 - PUBLISH THE CORRECTION ARTIFACT

Write `us-stocks-in-play/<date>-settled.md`. It carries:

- **the settled session volume and `RVol`** for every published name that was settled;
- **the names whose tier changed**, in a table: Ticker | Published tier | Settled tier |
  Published `RVol` | Settled `RVol` | Change | Why;
- **the corrected front-matter tier counts**, stated as the settled counts;
- **the AT-GATE names the 15:50 board flagged, resolved** - each now carries its settled tier;
- **the source health**: which names settled, which did not, and the fact that the 15:50
  board's volume was a floor.

The artifact must state plainly that **the 15:50 board's `RVol` was a floor and this is the
settled figure**, and it must name the 15:50 board it corrects (`us-stocks-in-play/<date>.md`)
so a reader knows which board the correction applies to.

**Do not restate the whole pre-close board.** The correction is the delta: what changed, and
the settled counts.

## STEP 5 - THE FUEL LOG (one line, for THIS fire)

Append **one** line to `us-stocks-in-play/logs.jsonl` for THIS fire:

- fetch the existing file first, then append - never overwrite;
- `slot` is **`settled`**, `name` is `us stocks in play settled`, and `artifact` is
  `us-stocks-in-play/<date>-settled.md`;
- the counts are the **settled** counts.

**This is a FIRE of its own and it gets its own line.** It must **not** add a second
`(date, preclose)` pair for the 15:50 fire - a duplicate `(date, slot)` pair is exactly the
defect measured on 2026-11-15, when a correction session appended three duplicate lines for
fires that had already logged themselves.

## STEP 6 - PUSH (the artifact AND the fuel log)

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
for U in "$B/push_artifact.sh" "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/push_artifact.sh"; do
  [ -s /workspace/push_artifact.sh ] || curl -sL -o /workspace/push_artifact.sh "$U"
done
sh /workspace/push_artifact.sh --out us-stocks-in-play --add us-stocks-in-play/<date>-settled.md --branch main
sh /workspace/verify_delivery.sh --path us-stocks-in-play/<date>-settled.md --branch main
```

**Do NOT pass `--msg`.** The default commit subject is derived from the artifact path and is
`cron 17b us-stocks-in-play-settled <date>`. A custom subject would break cron #90's triage.

**A `git push` that exits 0 is NOT proof of delivery** - a push piped into `head` returns
head's exit status and reports a rejected push as a success. That is why the delivery check
exists. Verify the **fuel log** landed too: `us-stocks-in-play/logs.jsonl` on `origin/main`.

## SHARED INSTRUCTIONS (fetch once)

Fetch `cloud-prompts/_shared/PROMPT-BLOCKS.md` and follow it in full - the source ladder, the
rules, the `## DELIVERY` reply format, and the fuel-log rules.

## CRITICAL REMINDERS
1. **The pre-close engine and the settlement engine are both fetched at RUN time**, with
   capability markers. If either fetch fails, do NOT improvise the correction - say so and stop.
2. **This slot does not overwrite the 15:50 board.** It publishes `<date>-settled.md`.
3. **One fuel-log line per fire**, with its own `slot` (`settled`). Never a second
   `(date, preclose)` pair.
4. **Do not re-research catalysts** and do not rewrite the gap verdicts.
5. The halt state is not measurable (the TradingView `halted` column is null on every row) -
   publish no halt count.
