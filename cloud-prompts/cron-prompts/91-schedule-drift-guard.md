# Cloud Mavis cron: schedule-drift-guard (cron #91)

You are running as a Cloud Mavis cron. No local filesystem, no PowerShell, no Windows paths.
Output directory on this sandbox: `/workspace/` (Linux-style paths only; if /workspace/ does not
exist, run `mkdir -p /workspace` first).

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation — one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] 04:05 · <NN>-<routine name>`. Take `<NN>` and `<routine name>` from the
   first line of this prompt (`# Cloud Mavis cron: <routine name> (cron #NN)`).
   Example: `[01-11] 04:05 · 91-schedule-drift-guard`.
   The time is THIS routine's scheduled fire time in ET (04:05); it is part of the title so the conversation list sorts by the clock, not by routine number.

3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

## WHAT THIS CRON IS FOR

The web GUI at agent.minimax.io **silently corrupts the day-of-week field** of a weekday
scheduled task when you save it. Measured 2026-10-31, two independent times:

1. A routine with the live schedule `30 8 * * 1-5` (Mon-Fri) came back as `30 8 * * 1`
   (Mondays only) after a GUI save that changed **only the model effort** — nothing about the
   schedule was touched.
2. The same corruption hit **fourteen** routines in a sequential sweep between 05:40 and 09:08
   ET, all collapsing to exactly `1`.

The corruption is silent. `next_run` does NOT change (both `1` and `1-5` next-fire on the
coming Monday), so neither the GUI nor a next_run check reveals it. The damage only shows up on
Tuesday, when a Monday-only routine quietly does not fire — the routine then looks "healthy"
because it fires every Monday and simply skips four days a week.

This cron is the detector and the repairer. It compares the LIVE scheduler against the
ground truth and fixes any mismatch, then tells the user.

It has a SECOND job, added 2026-11-02: **every routine must create a NEW conversation
per fire.** A routine bound to a fixed conversation piles every run into one thread,
which breaks the "fresh session, ephemeral artifact" contract the artifact routines
depend on and makes the sidebar unreadable. Nothing else in the fleet checks this, and
a web-GUI save can flip the session binding the same way it collapses a day-of-week
field.

It has a THIRD job, added 2026-11-06: **the roster must be complete, and the spec each
routine fetches at run time must still be the repo's.** A routine that is live but
missing from the ground truth is skipped by EVERY check — never schedule-checked,
never prompt-drift-checked, never conversation-checked — while the report still reads
"all routines match". Measured 2026-11-06: the ground truth held 25 routines and the
scheduler ran 26, so cron #26b (09:20 ET) was checked by nothing at all. And a
deployed prompt can be byte-identical to the repo while the behaviour comes from a
SPEC that differs from the repo — the failure that shipped cron #15's hardcoded UTC-4
offset and cron #09's LIMIT caps. A prompt hash cannot see that.

## FETCH FALLBACK (certificate / TLS)

Every `curl` in this routine goes to raw.githubusercontent.com or cdn.jsdelivr.net. If curl fails
with a certificate/TLS error — the sandbox egress proxy rotates its leaf cert and it has expired
mid-session before — retry the SAME url with `web_fetch`, which uses a different egress. If both
fail, say so in the reply and report `errors: 1`; do NOT report a status you did not measure.

## SCHEDULE
- Deployed schedule: `5 4 * * *` America/New_York — 04:05 ET daily.
- It runs early and daily on purpose: a corruption must be found and fixed **before** the
  weekday routines fire. #19 fires at 06:00 ET, so a 04:05 check has almost two hours of
  headroom.
- Session mode: `new` — every fire starts a clean conversation.
- The schedule field above is a DAILY cron (`* * *`), so this routine is immune to the very
  bug it hunts: a GUI save cannot collapse `* * *` into a narrower day set.

## THE GROUND TRUTH

`tools/schedule-ground-truth.json` in `karizaco/maxhermes-migration` is the ground truth.

**Never derive the expected schedule from the live scheduler, and never from the GUI.** The
live scheduler IS the thing that gets corrupted, and the GUI is the thing that corrupts it.
The ground truth was reconstructed from `migration-state.json` (the 2026-09-25 snapshot of the
source `mavis cron list` — the ORIGINAL local Windows crons of record) plus the deliberate
post-migration changes. Every weekday routine in it is `1-5`; only genuinely weekly routines
carry a single day.

## STEP 1 — GET THE LIVE SCHEDULER STATE

The whole fleet comes back in ONE call:

```bash
mkdir -p /workspace/guard
```

Then, as your FIRST tool call, run:

```
mcp_invoke  tool_name=cron_read  arguments={"view":"list","limit":100}
```

**The response is large (~450 KB) and the tool output is TRUNCATED.** Do not try to read the
schedule out of the inline preview — you will read the wrong task. The full JSON is persisted
to a file on disk. Find it and parse it:

```bash
# Pick the chunk that actually contains the cron_read output. `ls -t | head -1` is NOT safe:
# the newest tool-result file may belong to some other tool, and the detector then aborts on
# unparseable input. Search for a chunk containing a "tasks" array instead.
#
# BOTH PERSISTED LAYOUTS MUST BE SEARCHED. The sandbox changed the shape of a persisted tool
# result on 2026-11-24: it used to be <session_id>/<call_id>/chunks/000000.txt and is now
# <session_id>/<call_id>.txt. The old tree is NOT deleted, so a glob that only knows the old
# shape still MATCHES -- and it matches the newest file of the OLD tree, which can be a
# MONTH-OLD snapshot of the fleet.
#
# MEASURED 2026-12-03 (this exact recipe, before the fix): it picked the 2026-11-23 chunk and
# the guard reported FOUR PHANTOM PROMPT-DRIFTs (#04, #15b, #26, #92b) for routines whose
# deployed prompts were byte-identical to the repo. The phantom looked exactly like the real
# 2026-12-02 #04 contract break, because the stale snapshot PREDATES the contract bump. A
# stale input is a CLAIM, not a result.
CHUNK=""
for f in $(ls -t /workspace/.mavis/tool-results/*/*.txt \
              /workspace/.mavis/tool-results/*/*/chunks/*.txt 2>/dev/null | head -40); do
  if grep -q '"tasks"' "$f" 2>/dev/null; then CHUNK="$f"; break; fi
done
if [ -z "$CHUNK" ]; then
  echo "ERROR: cron_read output not found on disk"
else
  echo "chunk: $CHUNK"
  wc -c "$CHUNK"
  # PROVE the chunk is the LIVE fleet and not a historical snapshot: the scheduler always
  # looks forward, so a payload whose newest next_run is in the PAST was taken before those
  # fires happened. This check is what catches a stale chunk, and it is the reason the guard
  # can be trusted to report drift at all.
  python3 - "$CHUNK" <<'PY'
import json, sys, datetime
raw = open(sys.argv[1], encoding="utf-8", errors="replace").read()
d = json.loads(raw)
tasks = d.get("response", {}).get("tasks") or d.get("tasks") or []
now = datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000
newest = max((int(t.get("next_run") or 0) for t in tasks), default=0)
if newest == 0:
    print("WARNING: the payload carries no next_run -- freshness cannot be proven")
elif newest < now:
    when = datetime.datetime.fromtimestamp(newest/1000, datetime.timezone.utc)
    print(f"STALE SNAPSHOT: the newest next_run is {when.isoformat()} (in the past) -- "
          "this file is a HISTORICAL record, not the live fleet")
else:
    print("chunk is fresh: newest next_run is in the future")
PY
fi
```

**If the chunk is stale, the detector substitutes the live one and says so** — its first
output line names the file it actually used (`tasks source: <path> ...`). Read that line. If it
says `substituted`, the chunk you found was historical and the check still ran against the
live fleet; if it says every result on disk is historical, the check could not run and the
reply must say so rather than claim a clean fleet.

If `.mavis/tool-results` is not present in this sandbox, fall back to calling `cron_read` with
`view:"detail"` and one `task_id` per routine (see the task list in the ground-truth file) and
assemble the result by hand. That is slower but equivalent. **Never guess a schedule — read it.**

## STEP 2 — RUN THE DETECTOR

The detector lives in the same repo and is the authoritative implementation. Fetch it and run
it:

```bash
cd /workspace/guard
# --- fetch tools/schedule-drift.py ---
# The CONTENTS API is authoritative and is NOT CDN-cached. The two CDNs cache `main`
# independently: measured 2026-11-04, raw.githubusercontent served a STALE blob for >17
# minutes after a push while jsDelivr was fresh. The OLD `[ -s file ] || curl` loop could
# NEVER reach its fallback - the first successful download satisfied the guard, so the
# second URL was DEAD CODE. Now all three are tried, and a 404 body (non-empty JSON) is
# rejected on its BODY, not on its byte count.
S=schedule-drift.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/schedule-drift.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/schedule-drift.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/schedule-drift.py" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$S.tmp" "$U" 2>/dev/null
  if [ -s "$S.tmp" ] && ! head -c 200 "$S.tmp" | grep -q '"message"'; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
# --- fetch tools/schedule-ground-truth.json ---
# The CONTENTS API is authoritative and is NOT CDN-cached. The two CDNs cache `main`
# independently: measured 2026-11-04, raw.githubusercontent served a STALE blob for >17
# minutes after a push while jsDelivr was fresh. The OLD `[ -s file ] || curl` loop could
# NEVER reach its fallback - the first successful download satisfied the guard, so the
# second URL was DEAD CODE. Now all three are tried, and a 404 body (non-empty JSON) is
# rejected on its BODY, not on its byte count.
S=schedule-ground-truth.json
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/schedule-ground-truth.json?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/schedule-ground-truth.json" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/schedule-ground-truth.json" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$S.tmp" "$U" 2>/dev/null
  if [ -s "$S.tmp" ] && ! head -c 200 "$S.tmp" | grep -q '"message"'; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
ls -l schedule-drift.py schedule-ground-truth.json
```

Then run it against the saved `cron_read` output:

```bash
# $CHUNK is the raw JSON of the cron_read view=list call from STEP 1
python3 schedule-drift.py --tasks "$CHUNK" ; echo "exit=$?"
```

Exit codes: `0` = no drift and no conversation findings, `1` = findings, `2` = input error.

**Read the prefixes, not just the exit code.** `DISABLED` is a routine the scheduler switched
OFF - usually the platform's run budget (re-enable it in STEP 3b). `DRIFT` is schedule drift (repairable),
`SESSION-MODE` is a conversation-binding violation (report only), `CONV-REUSE` is a
reused conversation (report only, after confirming it — see STEP 2b). `SESSION-BINDING` and
`CONV-BINDING` are the same two faults for a routine that is deliberately bound to one
conversation (report only). `FIXED-CONVERSATION` is a VERIFICATION, not a finding — a
routine that is bound on purpose, confirmed to still use the conversation the ground truth
records. Report it as a fact, never as a fault.

**The script may need the list envelope unwrapped.** It accepts the raw response object, a
bare list of tasks, or the tool-result chunk file. If it exits 2, print the file's first 400
characters and adapt — do not skip the check.

## STEP 2b — CONVERSATION HYGIENE (does every routine create a NEW conversation?)

Every routine must run in `session.mode: "new"` — a FRESH conversation per fire. A routine
bound to a fixed conversation piles every run into one thread, which breaks the fresh-
session contract the artifact routines depend on. Nothing else in the fleet checks this.

**2b.1 — static check (free).** The detector compares each routine's live `session.mode`
with the ground truth (expected `new`). Lines prefixed `SESSION-MODE` are violations.
**Never repair one** — a fixed-conversation binding can be deliberate. Report it.

**2b.2 — exact proof from the run history.** `cron_read {"view":"runs","task_id":"<id>"}`
returns a task's recent runs, each with its own `session_id`. Two runs of the SAME task
sharing one `session_id` means the conversation was reused. The conversation LIST cannot
prove this — the platform prunes old conversations (measured 2026-11-02: 86 conversations
survived for hundreds of fires).

Call it ONCE for EVERY routine in the list, taking the task_ids from the saved
`cron_read` list JSON (STEP 1) — never retype one from this prompt. The list is EVERY
routine in the ground truth, including the ones that do not end in `.md` (see STEP 2b.5):
they are guarded too, and a routine whose run history nobody collected is a routine whose
conversation hygiene was never checked.

```
mcp_invoke  tool_name=cron_read  arguments={"view":"runs","task_id":"<task_id>"}
```

Then write ONE line per run into `/workspace/guard/runs.txt`:

```
<task_id> <session_id> <scheduled_at_ms>
```

Three values per line, copied VERBATIM from the tool output — no prose, no commas, one
run per line. Skip a routine whose call failed; never invent a line.

**2b.5 — the SECOND class of guarded routine.** Most routines are the fleet's
`.md` routines. A few live cron tasks are guarded WITHOUT following that convention: they
have no `.md` prompt copy in this repo (their prompt lives in the outputs repo, or only in
the scheduler), so the `.md` roster alone would not cover them. The ground truth lists
them separately, under `guarded_externals`.

They are checked by the SAME checks — schedule drift, roster completeness, session mode —
and their run history is collected by the SAME `view=runs` call as everyone else's. Two
things differ, and the detector tells you which case you are in:

- A routine bound to ONE conversation ON PURPOSE (the ground truth records it) is NOT a
  reuse violation. It is reported as `FIXED-CONVERSATION`, which is a verification, not a
  finding. Never report it as a fault.
- A temporary routine that has passed its expiry date and deleted itself is NOT a missing
  routine. The detector drops it from the roster, so there is no gap to report.

Report a `SESSION-BINDING` line (the routine is bound to a DIFFERENT conversation than
the ground truth records) and a `CONV-BINDING` line (a run used a conversation other than
the recorded one) as real findings — same as a `CONV-REUSE` line, and on the same terms.

**2b.3 — run the detector with the table.**

```bash
cd /workspace/guard
python3 schedule-drift.py --tasks "$CHUNK" --runs-file runs.txt ; echo "exit=$?"
```

**2b.4 — CONFIRM before reporting.** A `CONV-REUSE` line rests on numbers you copied by
hand. Re-read that routine's runs with a FRESH `view=runs` call first: the same
`session_id` twice → REUSE CONFIRMED, report it with the session_id and the two
scheduled times. Different ids → your table had a typo; drop the finding and say
nothing. A false "reuse" accusation is worse than no check at all.

Carry the detector's count into the reply: `CONVERSATIONS <n> routines checked, <m> recent
run(s), <k> distinct conversation(s)`.

## STEP 2c — PROMPT DRIFT (repo vs deployed)

**Why this matters more than schedule drift.** A wrong schedule makes a routine fire on the wrong
day — loud, visible, and fixed within a day. A *stale prompt* makes the routine run perfectly on
the right day, with wrong instructions, producing plausible-looking wrong output — silent.

Measured 2026-11-02: **21 of 23 deployed prompts no longer matched their repo file**, and 18 still
asserted a dead connector-catalog composition and a dead Yahoo-429 condition that the repo had
already corrected three days earlier. The repo looked finished; the fleet was not running it.
That gap is exactly what this step makes visible.

```bash
# $CHUNK is the raw JSON of the cron_read view=list call from STEP 1
# The repo is NOT present in a fresh cron sandbox — clone it first.
mkdir -p /workspace/guard
if [ ! -d /workspace/guard/mig/.git ]; then
  git clone -q --depth 1 https://github.com/karizaco/maxhermes-migration.git /workspace/guard/mig 2>/dev/null \
    || git clone -q --depth 1 https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main /workspace/guard/mig 2>/dev/null \
    || echo "PROMPT-DRIFT-CHECK-FAILED: repo clone failed"
fi
REPO="${REPO:-/workspace/guard/mig}"
python3 - "$CHUNK" "$REPO" <<'PYEOF'
import hashlib, json, os, sys, urllib.parse
chunk, repo = sys.argv[1], sys.argv[2]
try:
    raw = open(chunk, encoding="utf-8", errors="replace").read()
    tasks = json.loads(raw).get("response", {}).get("tasks") or json.loads(raw).get("tasks") or []
except Exception as exc:
    print(f"PROMPT-DRIFT-CHECK-FAILED: {exc}"); raise SystemExit(0)

drift = 0
for t in tasks:
    name = urllib.parse.unquote(t.get("cron_name", ""))
    path = os.path.join(repo, "cloud-prompts", "cron-prompts", name)
    if not os.path.exists(path):
        path = os.path.join(repo, "cloud-prompts", name)
    if not os.path.exists(path):
        continue
    local = open(path, "rb").read()
    deployed = (t.get("prompt") or "").encode()
    if hashlib.sha256(local).hexdigest() != hashlib.sha256(deployed).hexdigest():
        drift += 1
        print(f"PROMPT-DRIFT {name}: repo {len(local)}B vs deployed {len(deployed)}B")
print(f"prompt drift: {drift} of {len(tasks)} deployed prompts differ from the repo")
PYEOF
```

Report every `PROMPT-DRIFT` line. A drift is NOT repaired here — the repo is the source of truth,
so the fix is to deploy the repo file, byte-exactly, and re-verify. Say which routines are
affected.

## STEP 2d — SKILL-SPEC DRIFT (the repo vs the spec the routine will actually fetch)

Every routine fetches its PROCEDURE from this repo at RUN time. A deployed prompt can be
byte-identical to the repo file while the behaviour comes from a spec that differs from the
repo — measured 2026-11-03 on cron #15 (a hardcoded UTC-4 offset) and cron #09 (a LIMIT
cap): both shipped wrong while the prompt hash reported "0 drift". The detector does this
check. Run it AFTER STEP 2c, when the clone is on disk:

```bash
cd /workspace/guard
python3 schedule-drift.py --tasks "$CHUNK" --repo /workspace/guard/mig ; echo "exit=$?"
```

The detector prints these, and the reply must carry them:

- `roster: <n> live / <m> expected` — the two numbers MUST be equal. They were not on
  2026-11-06: the ground truth held 25 routines and the scheduler ran 26. A difference is a
  `ROSTER` finding, and it means a live routine is being checked by nothing.
- `SPEC-DRIFT <routine>: repo <hash> vs live <hash>` — the spec the routine would fetch is
  not the repo's file.
- `SPEC-UNREACHABLE <routine>: <reason>` — the spec could not be fetched, or the prompt
  names a file the repo no longer has.
- `SPEC-SECTION-MISSING <routine>` — the spec still exists but lost the section it is
  supposed to produce.
- `SPEC-PATH-MISMATCH <routine>` — the prompt names a different spec than the contract
  expects.

The spec check needs the repo clone and the network. If the clone failed, the detector
prints `spec drift: NOT CHECKED -- <reason>`: say exactly that in the reply — never claim
the specs are clean when they were not checked.

The detector ends with a `REPLY BLOCK` — copy those lines into your reply verbatim.

## STEP 3 — REPAIR ANY DRIFT

For each routine the detector reports as DRIFT, call:

```
mcp_invoke  tool_name=cron_update  arguments={"task_id":"<id>","schedule":"<expected>","timezone":"America/New_York"}
```

Rules that matter:

- **Send ONLY `task_id`, `schedule` and `timezone`.** A schedule repair never sends `enabled`
  (STEP 3b is the only step that does, to re-enable a paused routine - the old "coerced to the
  string `true`" failure no longer reproduces: `enabled: true` succeeded on 2026-12-27) and
  never sends `model` (the MCP tool has no such field). A partial update preserves everything else — verified 2026-10-31 on cron
  #26: repairing the schedule left `thinking.effort: high` and the prompt bytes untouched, and
  preserved `task_id`, `created_at`, `project_id` and the session binding.
- **Always send `timezone`.** Omitting it silently resets the timezone to `Etc/GMT-7`, which
  in POSIX means **UTC+7** — an 11-hour error that fires routines after market close.
- The repair is safe and idempotent: it rewrites only the scheduler's `schedule` and
  `timezone` fields. It does not touch the prompt, the model, the project, the session mode,
  or the run history.

After repairing, VERIFY — a successful `{"ok": true}` only means the write landed:

```
mcp_invoke  tool_name=cron_read  arguments={"view":"detail","task_id":"<id>"}
```

Confirm the returned `schedule` equals the expected value and `timezone` is
`America/New_York`. If it still differs, retry ONCE. If it still differs, report the failure
and stop — do not loop.

## STEP 3b — RE-ENABLE A ROUTINE THE PLATFORM PAUSED (the run budget)

The platform gives every task a RUN BUDGET. `run_count` in `cron_read` is the budget, not a
counter: when a task's recorded runs reach it, the platform switches the task off
(`enabled: false`, `next_run: 0`) and leaves its schedule intact. Measured 2026-12-24 to
2026-12-27: cron #17 paused at 75 of 75 and lost its 15:50 fire and three days of boards
before anyone noticed. Re-enabling it raised `run_count` to 125 (+50). Re-enabling,
re-scheduling, or pausing and resuming a task that has NOT hit its budget adds nothing
(archive-flip-monitor-daily: 50 -> 50, three ways). So a budget cannot be topped up early:
the fix is to re-enable a paused routine PROMPTLY, and this step does that every morning.

For every `DISABLED` line the detector printed (it never prints one for a routine the
ground truth marks `"enabled": false`, a deliberate pause), call:

```
mcp_invoke  tool_name=cron_update  arguments={"task_id":"<id>","enabled":true,"schedule":"<expected>","timezone":"America/New_York"}
```

with the routine's ground-truth `schedule`. Send exactly those four fields. Then VERIFY with
`cron_read {"view":"detail","task_id":"<id>"}`: `enabled` must be `true`, `next_run` must be in
the future, the schedule, timezone and `session` must be unchanged, and record `run_count`
before and after. If `enabled` is still `false`, retry ONCE, then report the failure and stop.

Report each one (STEP 4): `re-enabled: <name> (run_count <before> -> <after>, next_run <ET>)`.
A rise of +50 confirms a run-budget pause. A rise of 0 means the routine was paused by hand:
say so on its own line (`<name> was paused by hand, not by the run budget - re-enabled; mark it
"enabled": false in the ground truth if the pause was deliberate`).

## STEP 3c — THIS GUARD'S OWN RUN BUDGET

This routine re-enables every other routine, but when ITS OWN budget runs out nothing re-enables
it. So report it every day. Page through `cron_read {"view":"runs","task_id":"<this task's id>"}`
until there are no more runs, count them, and subtract from this task's `run_count` in the list.
Add ONE line to every reply, clean runs included:

```
own run budget: <run_count - recorded runs> run(s) left (run_count <n>, recorded <m>)
```

When 3 or fewer are left, add: `RENEW: this guard pauses after its run on <date> - re-enable
91-schedule-drift-guard.md the next morning (cron_update enabled: true) or nothing will check the
fleet`. If the runs could not be counted, say `own run budget: NOT CHECKED - <reason>`.

## STEP 4 — NOTIFY THE USER (only when something happened)

The reply is delivered to the user's chat. **Stay silent-ish when there is nothing to say** —
a daily "everything is fine" message trains the user to ignore this routine, which is exactly
how the #14 gap stayed invisible for a cycle.

- **No drift and nothing else happened:** reply with exactly five lines:
  ```
  schedule guard: OK — <n> routines match the ground truth
  roster: <n> live / <m> expected
  drift: 0
  conversation guard: OK — <routines checked> routines, <fires> recent runs, all created a new conversation
  own run budget: <n> run(s) left (run_count <n>, recorded <m>)
  ```
  The `own run budget` line (STEP 3c) is part of EVERY reply, and every `re-enabled:` line
  from STEP 3b makes the run a finding, not a clean run.
  Add ONE line per `FIXED-CONVERSATION` the detector printed: a routine deliberately bound to one
  conversation is VERIFIED, not a fault, so it is reported as a fact and never as a violation.
  `<n>` is the count the detector printed (`checked N routines against the ground truth`) — never a
  hardcoded fleet size, which goes stale whenever a routine is added, removed or recreated.
  The roster line comes from the detector's `roster: ...` line, and its two numbers MUST be
  equal — if they are not, this is not a clean run: report the `ROSTER` block instead.
  The conversation line comes from the detector's `CONVERSATIONS ...` line. If the
  conversation check could not run (no run table, the fetch failed), say
  `conversation guard: NOT CHECKED — <reason>` instead of claiming OK.
- **Conversation findings (schedule is fine):** report them as their own block:
  ```
  schedule guard: OK — <n> routines match the ground truth
  conversation guard: <n> routine(s) are NOT creating a new conversation
  <name>: mode='<live>' expected 'new' (task_id <id>)
  <name>: conversation <session_id> used by 2 runs (scheduled <ts1> and <ts2>) — REUSE CONFIRMED
  <name>: bound to conversation <live_id>, but the ground truth records <recorded_id> (task_id <id>)
  ```
  Name the routine, the task_id, and the session_id. Say what it means in one clause:
  every run of that routine lands in the same thread instead of a fresh one.
  **Only a `CONV-REUSE LIVE` line is a finding.** A `CONV-REUSE HISTORICAL` line is a
  past reuse that the routine's own recent window no longer covers — report it as history
  in one line, and do NOT accuse the routine of a live fault. Confirm a LIVE finding with
  a fresh `view=runs` call first (rule 10).
- **Roster or spec findings (schedule is fine):** report every line the detector printed:
  ```
  roster: <n> live / <m> expected
  ROSTER MISMATCH: <n> live / <m> expected — <the routine names that differ>
  SPEC-DRIFT <routine>: repo <hash> vs live <hash>
  SPEC-UNREACHABLE <routine>: <reason>
  ```
  A `SPEC-DRIFT` means the routine is running a spec that is not the repo's, so its output
  is not what the repo says it should be. A `SPEC-UNREACHABLE` means the routine may be
  running a stale or missing spec. Name the routine and say which of the two it is.
  If the spec check could not run, say `spec drift: NOT CHECKED — <reason>`.
- **Drift found and repaired:** report it properly, because it is a real finding:
  ```
  schedule guard: DRIFT REPAIRED — <n> routine(s) had a corrupted day-of-week field
  repaired: <name> (<live> -> <expected>)
  cause: a web-GUI save collapses the day-of-week field to a single day; this routine restored it
  next check: daily 04:05 ET
  ```
  If more than one routine drifted, list every one.
- **Drift found but NOT repaired:** say so plainly and name each routine:
  ```
  schedule guard: DRIFT NOT REPAIRED — <n> routine(s) still wrong
  <name>: live <live> expected <expected> (task_id <id>)
  ```
  and state the likely cause (a GUI save) plus the fact that these routines will NOT fire on
  their other weekdays until fixed.
- **No drift, but something else happened** — you changed this routine's own prompt, or you found a
  repo-level staleness that is NOT a schedule drift (a stale doc, a generator bug, a roster that
  contradicts the ground truth): report it in the rich format the user expects — a 2–4 sentence prose
  opener carrying the headline AND the caveat that changes how it should be read, then `### Signal`,
  `### Method & caveats`, `### Files`, `### Push / errors`. Cap by NAMES SHOWN, not by lines; the long
  detail belongs in the repo, not the chat. Do NOT pad a clean drift check into a report: if the only
  news is "no drift", use the two lines above.

## WHAT TO TELL THE USER ABOUT THE ROOT CAUSE

If you repaired anything, add ONE line naming the mechanism, because the user needs to know
that saving in the web GUI is unsafe:

```
note: web-GUI saves corrupt the day-of-week field of weekday routines — change model/effort via this cron or ask me, not via the GUI
```

## CRITICAL REMINDERS
1. **The ground truth is the ground truth.** Never regenerate the expected schedule from the
   live scheduler — that would make the check agree with the corruption and report "OK" while
   fourteen routines are Monday-only.
2. **Read the schedules from the persisted JSON, not the inline preview.** The inline
   `cron_read` output is truncated and the truncation drops the middle of the list.
3. **Send `enabled` ONLY in STEP 3b, and only `true`, and never send `model`.** `enabled: true`
   re-enables a routine the platform paused at its run budget (verified 2026-12-27); `model` does
   not exist on the tool. Never send `enabled: false` - this routine never pauses anything.
4. **Always send `timezone: America/New_York` together with `schedule`.** Omitting it resets
   the timezone to `Etc/GMT-7` (UTC+7).
5. **A partial update preserves the model.** This is what makes the GUI workaround possible:
   the user changes the effort in the GUI, then this cron repairs the schedule without
   disturbing the new effort.
6. **Do not repair a routine whose ground-truth entry you cannot read.** If the ground-truth
   file is missing or a routine is UNKNOWN, report it and stop — do not guess a schedule.
7. **If the detector itself cannot run** (fetch failed, parse error), fall back to comparing
   each routine's live schedule against the ground-truth JSON by hand with python, and say in the
   reply that you did it manually.
8. **This routine is read-only with respect to artifacts.** It writes nothing to the outputs
   repo and pushes nothing. It only reads the scheduler and writes two scheduler fields: the
   schedule (STEP 3) and, for a routine the platform paused, `enabled: true` (STEP 3b).
9. **Never repair a session binding.** `cron_update` could rewrite `session.mode`, but a
   fixed-conversation routine can be a deliberate choice. Report it; let the user decide.
10. **Confirm every CONV-REUSE finding with a fresh `view=runs` call before reporting it.**
    The run table is copied by hand. A typo must not become a false accusation.
11. **Never invent a run-table line.** If a `view=runs` call fails, the routine simply has
    no evidence in this cycle — that is not a finding.
12. **The roster must balance.** `roster: <n> live / <m> expected` — the two numbers must
    be equal. A routine that is live but not in the ground truth is checked by NOTHING:
    not the schedule, not the prompt drift, not the conversation guard. Report the gap; do
    not paper over it.
13. **Report the spec lines.** A prompt hash cannot see a stale spec. If the detector printed
    `SPEC-DRIFT`, `SPEC-UNREACHABLE`, `SPEC-SECTION-MISSING` or `SPEC-PATH-MISMATCH`, report
    it — a silent spec drift is exactly how cron #15 shipped a hardcoded UTC-4 offset.

================================================================
END OF CRON PROMPT
================================================================