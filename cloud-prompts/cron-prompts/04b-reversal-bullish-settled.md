# Cloud Mavis cron: reversal-bullish-settled (cron #04b)

You are running as a Cloud Mavis cron. No local filesystem, no PowerShell, no Windows paths.
Output directory on this sandbox: `/workspace/` (Linux-style paths only; if /workspace/ does not exist, run `mkdir -p /workspace` first).

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation — one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] 16:25 · <NN>-<routine name>`. Take `<NN>` and `<routine name>` from the
   first line of this prompt (`# Cloud Mavis cron: <routine name> (cron #NN)`).
   Example: `[01-11] 16:25 · 04b-reversal-bullish-settled`.
   The time is THIS routine's scheduled fire time in ET (16:25); it is part of the title so the conversation list sorts by the clock, not by routine number.

3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

## SCHEDULE
- Original local schedule: (new slot) 16:25 ET weekdays
- Deployed schedule: `25 16 * * 1-5` America/New_York — **16:25 ET**, Mon-Fri.
- **NEW 2026-12-11.** This slot is the SETTLED half of cron #04. Cron #04 fires at **15:40 ET**
  and publishes the LIVE, provisional read (`reversal-bullish-3_55.{md,csv}`); this slot fires
  at **16:25 ET** and publishes the SETTLED read (`reversal-bullish-settled.{md,csv}`).
  Two slots, two files, never the same file.
- The day-of-week field is set in the SCHEDULER, so this routine does not fire at all on
  weekends: no agent invocation is spent discovering it is a weekend, and no weekend SKIPPED
  file is written. The WINDOW CHECK below keeps the one guard a cron expression cannot
  express — the market-holiday list.


## SIGNAL DAY - THIS SLOT READS **TODAY'S SETTLED CLOSE**

**This slot reads the same session cron #04 read at 15:40 ET, but on the SETTLED 16:00 close.**
The 15:40 read is provisional: the closing auction can still move the close, the DCR and the
stop. Measured 2026-12-10: CAG bar only turned green at 15:45 ET and GIS only at the close,
so a 15:40 read misses names whose reversal bar forms into the bell. This slot catches them.

**The entry has moved: this is a NEXT-SESSION entry.** At 16:25 ET the 15:58-16:00 ET close
window has closed, so the actionable entry is the NEXT session's open (and the stop goes in
the morning after that open, at the published level). Say that in the artifact and in the reply.

**Never report yesterday's settled candle as today's signal.** shibui is end-of-day, so the
"latest settled date in shibui" is YESTERDAY. The engine day-alignment assertion proves which
session is being scanned; read its JSON report before writing anything.
**Run the screen - do not re-implement it.** The skill's §5 carries the whole procedure: the
day-alignment assertion that proves which session is being scanned, the data path, the gates and
the trading-view paging trap. Read §5, then:

```bash
mkdir -p /workspace/tools
S=/workspace/tools/reversal_bullish.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/reversal_bullish.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/reversal_bullish.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/reversal_bullish.py" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$S.tmp" "$U" 2>/dev/null
  # The CAPABILITY MARKER is mandatory. The raw CDN has been measured serving a stale blob
  # for >17 minutes after a push, and a copy of the OLD script would publish the OLD stop
  # rule and the OLD artifact shape - the run would look clean and be wrong. The contents
  # API is authoritative and is NOT CDN-cached, so it is tried FIRST.
  if [ -s "$S.tmp" ] && grep -q 'bonde-artifact-v7' "$S.tmp" 2>/dev/null; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
if [ ! -s "$S" ] || ! grep -q 'bonde-artifact-v7' "$S"; then
  echo "reversal_bullish.py: UNAVAILABLE (no copy carrying the current contract marker)"
  echo "no artifact; no push"
  exit 1
fi
python3 "$S" --date "$(TZ=America/New_York date +%F)" --out-dir /workspace/bonde-settled
# The engine writes a FIXED stem (reversal-bullish-3_55.*). This slot publishes the settled read
# under its OWN name, so move the files AFTER the engine has written them. Never run the engine
# with --out-dir /workspace/daily-screens/$DATE - that would overwrite cron #04 live file.
mkdir -p "/workspace/daily-screens/$DATE"
mv /workspace/bonde-settled/reversal-bullish-3_55.md  "/workspace/daily-screens/$DATE/reversal-bullish-settled.md"
mv /workspace/bonde-settled/reversal-bullish-3_55.csv "/workspace/daily-screens/$DATE/reversal-bullish-settled.csv"
```

Read its JSON report: `mode` is `LIVE` / `NO_SESSION` / `DEGRADED` / `SETTLED_REPLAY`, `passing` is
the candidate count, `history_source` is shibui or nasdaq. Exit code 3 means "no US session today"
- a clean outcome, not a failure.

- `NO_SESSION` -> write the no-session artifact, push it, and say so. **Do not substitute the
  previous session's scan.**
- `DEGRADED` -> the artifact is not tradeable. Say so plainly and promote no names.
- `LIVE` -> the signal is today's candle. The entry is today's close.

Then reduce to 1-3 ideas the way Bonde does - "the reversal bar has to jump off the chart", "no
catalyst, no trade" - and give every candidate in the reply a named catalyst.

## SETTLED-READ RULES (this slot only)

1. **Read the bar at ~16:20-16:25 ET, not at 16:02.** TradingView daily bar does not carry the
   16:00 close for the first ~20 minutes after the bell (measured 2026-11-10: the 16:02 and 16:04
   reads still carried a PRE-AUCTION print; only the 16:23 read carried the official close). The
   engine reports `candle_settled: true|false` - publish it.
2. **Cross-check the close against `market-recap get_quotes`** (Yahoo, `as_of` 16:00:00 ET,
   `market_state: post`). If the scanner close and the quote close differ by more than
   ~0.3%, the bar is not settled: re-read in a few minutes and try again. If it still cannot be
   repeated after ~16:40 ET, publish with that caveat and say the close is provisional - never
   publish a print nobody can trade at.
3. **Re-derive the candidate set from THIS read, not from the 15:40 read.** The gate matrix, the
   stop class and the promoted set all change with the final print. Do NOT copy the 15:40
   candidates forward, and do not read cron #04 artifact as your candidate list.
**The entry is the NEXT session's open**, and the stop is placed the morning AFTER that open.
   Amend the engine method bullet that says "Bonde buys at 15:55-15:58 without a stop" so it
   describes THIS slot entry, and say plainly that the 15:58-16:00 ET window has closed.
5. **NEVER write, move, or overwrite `reversal-bullish-3_55.{md,csv}`.** Cron #04 owns that
   file. Two producers writing one filename means the later fire silently overwrites the earlier
   one - and cron #04 fires 45 minutes earlier, so its file would always die.
6. **Publish both what changed and what did not.** Say which names the 15:40 read missed and
   which it carried, so the reader can see what the settlement added.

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
sh "$S" --scheduled-at-ms "$SCHEDULED_AT_MS" \
   --out daily-screens --name reversal_bullish_settled \
   --label "Cron #04b reversal-bullish-settled" \
   --nn 04b
```

If the script exits non-zero, the fire is OUT OF WINDOW: do not fetch the skill, do not write
an artifact, do not push. The skip marker it wrote IS the audit trail for this run.

**Reply format for an out-of-window skip.** The `## DELIVERY` block expects a push line and
an errors line; a skipped fire has neither an artifact nor an error. Reply with these lines
and nothing else - do not narrate the tool calls and do not write an artifact:

```
out-of-window: <reason printed by the script>
file: no artifact (window check declined this fire - daily-screens/$DATE.md is intentionally absent)
push: marker pushed (refs/skipped-markers/$FIRE_DATE_SKIPPED_reversal_bullish_3_55.md) | marker push FAILED | marker push skipped (push script unavailable)
errors: 0
```

## SKILL SPEC (FETCH ONCE)
The skill's procedure body lives here:
  https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/skills/stock-screener-suite/SKILL.md?ref=main

**FIRST tool call:** `curl -sL -H "Accept: application/vnd.github.raw" -H "Authorization: Bearer ${GITHUB_TOKEN}" "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/skills/stock-screener-suite/SKILL.md?ref=main"` (or `web_fetch` if available). Read the procedure in full. Do NOT skip this step.
Then follow the procedure verbatim, with these Cloud adaptations below.


## BONDE GATES (corrected 2026-11-02 — read together with the skill spec)

The gate values in the skill's §5 table are Bonde's **published** ones. Four of them changed on
2026-11-02 after an audit of the 2026-10-26 signal bar (full write-up:
`daily-screens/2026-10-27/reversal-bullish-3:55-CORRECTION.md` in karizaco/minimax-cloud-outputs):

1. **DCR ≥ 0.60, not 0.50** — Bonde's published `(c-l)/(h-l) >= .6`, i.e. the close sits in the top
   40% of the day's range. The old 0.50 floor let dojis with a dominating upper wick through.
2. **Prior decline = a real washout** — the bar must undercut the prior close by ≥ 1.5% intraday
   **and** the stock must be down ≥ 3% over the 3 preceding sessions (or ≥ 3% over 5). The old
   `close < close_2d_ago` was satisfied by a single marginal down day, so a sideways drift passed it.
3. **The hammer test replaces the tail:body ratio** — `(o-l) > (c-o)` plus lower shadow ≥ 2× upper
   shadow. The ratio explodes on a near-doji body (15×–17×) and is not a usable gate; quote it as a
   description, never as a pass/fail.
4. **Price floor $5, not $15** — Bonde's published `c >= 5`. "Prefer higher priced stocks" is a
   **ranking** preference applied when ordering the final list, not a filter.

**Three more gates changed on 2026-12-02 (contract v5) after a 53-session audit** (measured,
traded on Bonde's own stop rule; the old gate set had a 5-day mean of +0.18% with a 95% CI
of [-0.24, +0.67], i.e. indistinguishable from zero):

5. **GREEN BODY** — the signal bar must close at or above its open (`close >= open`). The
   published shadow test `(o-l) > (c-o)` is trivially TRUE for a red bar, so the gate set
   never tested direction. The artifact publishes the bar's direction as `body_dir`.
6. **VOLUME CONVICTION** — the session must trade at least its own 30-session average volume
   (`vol_vs_30d_avg_pct` >= 100), and the candidates are **RANKED** by that ratio (descending),
   then by DCR. Measured: 5-day mean +0.70% (95% CI [+0.02, +1.51]).
7. **ADR floor softened 3% → 2%** — the names that failed the 3% floor did BETTER than the
   passers (T+5 +0.68% vs +0.18%) and were stopped out far less often (44.8% vs 61.3%).

**One more gate changed on 2026-12-17 (contract v6), and the VOLUME floor was re-tested.**

8. **AT MOST 2 CONSECUTIVE DOWN CLOSES into the signal bar** (`drop_days <= 2`). Three down
   closes in a row is a slide, not an exhaustion — the reversal bar has to turn AFTER a washout,
   not inside one. Measured over 65 rebuilt sessions (2026-09-16 → 2026-12-16), scored on
   Bonde's own stop rule: the names it removes average +0.27% at T+5 (CI [-0.71, +1.52]) against
   +1.22% (CI [+0.10, +2.52]) for the names it keeps, and they are stopped out on day 1 68.0% of
   the time against 49.0%. The artifact publishes `drop_days` on every row.

   The **volume-conviction floor was re-tested the same way and did NOT change**: the names that
   failed ONLY that floor average +0.07% at T+5 against +0.92% for the passers, so the floor
   stays at `vol_vs_30d_avg_pct` >= 100. Full write-up:
   `docs/IMPROVEMENTS-cron04-2026-12-17-volume-gate-and-down-closes.md`.
**Two more contract changes on 2026-12-18 (v7).**

9. **THE STOP TRAVELS WITH ITS VARIANTS.** `stop` is still THE stop (Bonde's rule with the 2.5%
   max-loss cap). Every row also publishes `stop_uncapped` (his default level with NO cap — the
   body low, or the bar low when the body low sits on the entry) and `stop_cap35` (the same level
   under a 3.5% cap). Both are reference-only: they exist so the cap can be measured on the same
   book instead of argued about. The checker re-derives both from the published fields.
10. **THE 5-DAY-LOW WINDOW IS READ OFF ONE SERIES, and the seam is asserted.** The history is
   fetched including the signal session when the provider has one; when it does not (the live
   slot, before the close) the scanner's implied prior close must agree with the history series'
   prior close within max(0.02, 0.4%), or the name is NOT published. `low_4_prev`, `low_5_prev`
   and `f1_window_source` travel on every row.
The long-term-trend gate is UNCHANGED, and so is the tight body-low stop (scaling the stop
to each stock's own volatility made returns worse). Full write-up:
`docs/IMPROVEMENTS-cron04-reversal-bullish.md` and
`docs/GATE-AUDIT-cron04-november-2026.md` in karizaco/maxhermes-migration.

The **stop** is Bonde's own rule (corrected 2026-11-12, contract v4): the **low of the candle
body** is the default and is used whenever it is a real level (more than 0.10% below the entry);
the signal bar's **low** is his explicitly sanctioned ALTERNATIVE, legal only when it is within
2.5% of the purchase price, and it is used when the body low is degenerate — i.e. when it sits on
the entry (0.07% wide on the 2026-10-26 CBRE bar, 0.00% on ADBE and TRI on 2026-11-10, where a
stop AT the entry is not a stop). A shadow low more than 2.5% from the entry is not a legal stop,
so the body low stands; if the body low is degenerate too, the row is `NO_LEGAL_STOP` and the
name is NOT a trade. The stop is placed the **next morning**, not at the entry: Bonde buys at
3.55-3.58 **without a stop**. Both levels, the body/shadow distances and the degeneracy flag are
published on every row, and `tools/check_bonde_artifact.py` asserts the rule.

**The gate values above are what the screen applies.** They are implemented in
`tools/reversal_bullish.py` - run it, per the SIGNAL DAY section above, rather than writing the
SQL by hand. The canonical reference SQL is `emit-sql reversal_bullish <date>` in the skill's
`scripts/screen.py` (60-day window, `rn = 1` per symbol, `shibui.valuation` reduced to each
symbol's most recent row); it is a **settled** scan, so it is for a delayed replay only - it can
never produce a same-day entry.

Two things the screen cannot do:

- **Reduce to 1-3 ideas** the way Bonde does - "the reversal bar has to jump off the chart", "no
  catalyst, no trade". A floor-exact DCR or a stop-distance tie-breaker is **not** a reason to
  promote a name, and every candidate in the reply needs a named catalyst.
- **On a delayed replay only** (the scheduled date is not today), resolve each candidate against
  that session's close and report a *noise breach* (a close a few cents below a doji body stop)
  separately from a *structural failure* (the session undercut the signal bar's low). Never report
  both as "stop hit".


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

**If that fetch fails**, write a stub artifact with `_source=prompt_blocks_fetch_failed` and reply
with the failure. Do NOT improvise the source ladder, the fallback chain or the reply format from
memory — those are what keep a degraded run honest.


## OUTPUT
Write the artifact to (Windows-safe basename — underscore, never colon):
  `/workspace/daily-screens/{date}/reversal-bullish-settled.md`
  `/workspace/daily-screens/{date}/reversal-bullish-settled.csv`

**Do NOT write `reversal-bullish-3_55.*` in this directory** - cron #04 (15:40 ET) owns the live
file, and this slot must never overwrite it. The two artifacts sit side by side and describe the
same session from two clocks: the live read (provisional, entry = today close) and the settled
read (final, entry = the next session open).

The `{date}` placeholder is the fire's **scheduled** date in US/Eastern, `YYYY-MM-DD`. Resolve it
from the run's `scheduled_at_ms` (`cron_read view:runs` → `run.scheduled_at_ms`), not from `date`
at execution time. If they differ, this is a **delayed replay**: rebuild for the scheduled date,
do NOT write a SKIPPED marker, and say in the artifact that it is a reconstruction produced late.
A replay is normal, not an error.
(Literal text "{date}" in this template — replace it with the actual date.)

If the skill produces multiple outputs (e.g. .md + .csv, or per-region files), write all of them in the same `/workspace/daily-screens/{date}/` subdirectory, with `{date}` as part of each filename.

## GIT PUSH (OPTIONAL)

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
for U in "$B/push_artifact.sh" "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/push_artifact.sh"; do
  [ -s /workspace/push_artifact.sh ] || curl -sL -o /workspace/push_artifact.sh "$U"
done
sh /workspace/push_artifact.sh --out daily-screens --add daily-screens/{date}/reversal-bullish-settled.md --branch main
sh /workspace/verify_delivery.sh --path daily-screens/{date}/reversal-bullish-settled.md --branch main
```

**If the push script cannot be fetched**, use the inline fallback in
`cloud-prompts/_shared/push_artifact.sh` — but never `git add -A`, and never
`git push … | head -3` (that returns head's exit status and reports a rejected push as success).

## DELIVERY VERIFICATION (MANDATORY - do this after the push block)

The push above already verifies its own delivery: `push_artifact.sh` calls `verify_delivery.sh`
and only reports `push: ok` when the path is present on the remote branch.
Run it again if you need to re-check:

```bash
sh /workspace/verify_delivery.sh --path daily-screens/{date}/reversal-bullish-settled.md --branch main
```

A `git push` that exits 0 is **not** proof of delivery — a push piped into `head` returns head's
exit status (always 0) and reports a rejected push as a success. That is why the delivery check
exists, and why the push script must never be run with `git push … | head -3`.

## CRITICAL REMINDERS
1. Skill URL above MUST be fetched first. If the fetch fails, write a stub artifact with `_source=skill_fetch_failed` and reply with the failure. Do NOT improvise the procedure from memory.
2. Use ONLY the tools named in the RUNTIME DATA-SOURCE CONTRACT above (`web_search`, `web_fetch`, `bash`). Do NOT call the `mcp__*` tools — they are not
   registered in this runtime — and do not invent tool names.
3. The cron session is fresh each time — there is no shared state. Treat every artifact as ephemeral unless pushed.
4. If the cron fires outside its intended window (a US market holiday — the scheduler owns the day-of-week, so a weekend fire cannot happen), exit cleanly with "out-of-window: <reason>". Do NOT run a degraded version.
5. **The signal is TODAY's live session.** Never report yesterday's settled candle as today's signal. If the tool prints `mode: NO_SESSION`, there was no US session - write the no-session artifact, push it, and say so; do NOT substitute the previous session's scan.
6. **If `mode: DEGRADED`, the artifact is not tradeable.** Say so plainly in the reply. Do not promote names from a degraded run.
7. **Run `tools/reversal_bullish.py`.** Do not re-implement the gates by hand - the day-alignment assertion is what keeps the signal on the right day.
8. **This slot publishes the SETTLED read, to its OWN file.** Read the bar at ~16:20-16:25 ET, cross-check the close against `market-recap get_quotes`, re-derive the candidate set from THIS read, publish the entry as the NEXT session open, and never touch `reversal-bullish-3_55.*`.
9. **Gate the artifact before the push.** Run `tools/check_bonde_artifact.py` (fetch it at run time, same 3-URL ladder, marker `bonde-artifact-v7`) against `reversal-bullish-settled.md` and `reversal-bullish-settled.csv`, plus the reply file. A failing check means the artifact does not ship.

================================================================
END OF CRON PROMPT
================================================================
