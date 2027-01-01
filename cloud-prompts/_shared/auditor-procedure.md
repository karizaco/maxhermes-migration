# cron #90 delivery-auditor — THE PROCEDURE

AUDITOR_PROCEDURE_V1
AUDITOR-REPLY-HYGIENE-V1
PROCEDURE_VERSION: 2026-12-20.1

This file is the PROCEDURE for cron #90 (delivery-auditor). It is fetched at RUN time by the
routine's prompt, which carries only the title block, the fetch ladder and the REPLY FORMAT.

WHY IT IS A FILE AND NOT INLINE
-------------------------------
The procedure was ~62 KB inside the prompt. A prompt that size cannot be deployed
byte-exactly: hand-emitting it drifts (measured: a 31 KB paste drifted 4 -> 1 -> 0 over three
tries), and a drifted prompt is worse than an unredeployed one. Moving the procedure here
means the DEPLOYED PROMPT is ~5 KB - small enough to paste byte-exact on the first try - and
every future change to this procedure lands on the next 07:00 ET fire with NO `cron_update`
and NO prompt drift. That is the same pattern the other 21 routines use for their skills.

THE MARKER IS MANDATORY, NOT DECORATION
---------------------------------------
`AUDITOR_PROCEDURE_V1` at the top of this file is what the prompt's fetch ladder demands.
An OLDER copy of this file is still published, and the CDNs cache `main` independently
(measured 2026-11-04: raw.githubusercontent served a stale blob for >17 minutes while
jsDelivr was fresh). Without the marker check you would silently run the OLD procedure and
believe it was the new one. The contents API is authoritative and is NOT CDN-cached, so it
is tried FIRST; the git blob API for the sha the contents API names is tried second, because
that blob IS the tip of `main` and can never be older than any mirror.

WHAT IS NOT IN HERE
-------------------
The REPLY FORMAT lives in the PROMPT, not here - it is the contract with cron #91's triage,
and the prompt is the thing that is deployed byte-exactly. If this file and the prompt ever
disagree about the reply format, THE PROMPT WINS.

HOW TO READ THIS FILE (it is ~64 KB and the read tool truncates at ~50 KB)
----------------------------------------------------------------------
Read it in TWO BOUNDED CHUNKS and never let a read come back truncated:

    sed -n '1,520p' /workspace/auditor-procedure.md     # or: read with offset=1, limit=520
    sed -n '521,1100p' /workspace/auditor-procedure.md   # or: read with offset=521

A truncated read is not a shorter read: the tool drops the MIDDLE of the file and
can alter a character on the way through. This file's tables carry ARTIFACT PATHS,
and a path decides a MISSING verdict - a mangled path produces a false gap. If a
read comes back truncated, re-read the missing range with an explicit offset and
confirm any path you are about to publish with a `grep` against the file itself.

The procedure is fetched at RUN time, so every fix in it lands on the next 07:00 ET
fire with NO `cron_update` and NO prompt drift.

The auditor writes one file to the outputs repo's `audit/status` branch and NOTHING to
`main`. That is not negotiable and it is not in this file either - it is in the prompt.

================================================================================

## WHAT THIS CRON IS FOR

Every other routine verifies **its own** delivery (`git cat-file -e "origin/main:<path>"`).
That is necessary but not sufficient: **a routine that never fires cannot verify itself.**
Cron #22 ran for months with a schedule that contradicted its own window check — it skipped
every single fire and never produced a single artifact, and nothing noticed. The per-run check
is blind to exactly that failure mode. (That schedule has since been fixed; the failure mode it
exposed is the reason this cron exists.)

This cron is the external observer. It reads the cron roster, works out what SHOULD have run
against what actually landed on `origin/main`, and reports the difference. It writes no artifact
to the outputs repo and it changes nothing — it is read-only auditing plus one small status file.

## STEP 1 — WINDOW CHECK

```bash
NOW_ET=$(TZ=America/New_York date +"%Y-%m-%d %H:%M %u")
echo "audit start: $NOW_ET (dow %u, 1=Mon..7=Sun)"
```

Never skip. This cron must run every day, including weekends and holidays, because a missing
artifact on a Saturday is exactly the kind of thing that goes unnoticed otherwise.

## STEP 2 — CLONE THE OUTPUTS REPO (read-only)

```bash
cd /workspace
export GIT_SSL_CAINFO=/etc/ssl/certs/agent-identity/sandbox-gateway-ca.crt
export SSL_CERT_FILE="$GIT_SSL_CAINFO"
export CURL_CA_BUNDLE="$GIT_SSL_CAINFO"
export HOME=/workspace/.home; mkdir -p "$HOME"
git config --global http.sslCAInfo "$GIT_SSL_CAINFO"
git config --global user.email "maxhermes-cloud@local"
git config --global user.name "MaxHermes Cloud Cron"
git init -q 2>/dev/null || true
git remote add origin "https://x-access-token:${GITHUB_TOKEN}@github.com/karizaco/minimax-cloud-outputs.git" 2>/dev/null || \
  git remote set-url origin "https://x-access-token:${GITHUB_TOKEN}@github.com/karizaco/minimax-cloud-outputs.git"
git fetch -q origin main
# `master` is the repo's DEFAULT branch (GitHub's default_branch cannot be changed
# without repo Administration scope), but every routine pushes to `main`. So `master`
# is kept as a fast-forward MIRROR of `main` - the same commits, so a plain `git clone`
# lands on current artifacts. Always fetch `main` explicitly.
rm -rf /workspace/.audit
# --no-checkout: the audit NEVER reads a file from disk. Every check is
# `git ls-tree` / `git log` / `git cat-file` against origin/main. The full
# checkout wrote 1,936 files and printed ~8 KB of "Updating files: 6% (131/1936)"
# progress noise into the context - measured 2026-11-12: 23.9 s of the 245 s run
# for zero audit value. `--no-checkout` keeps the ref and the directory.
git worktree add -f --no-checkout /workspace/.audit origin/main
cd /workspace/.audit
git rev-parse --short origin/main | sed 's/^/  origin\/main = /'

# --- keep the default branch in step with main ---
# `master` is the default branch and every routine pushes to `main`. Fast-forward
# `master` to `main` so a plain `git clone` never lands on a stale tree. This moves a
# branch POINTER only - it never writes, deletes or rewrites an artifact, and it is
# fast-forward-only, so it can never lose a commit.
#
# NOTE the explicit refspec `origin/main:master`. The earlier form used
# `git push origin FETCH_HEAD:master`, but `git ls-remote` does NOT populate
# FETCH_HEAD (only `git fetch` does), so that push always failed with
# "src refspec FETCH_HEAD does not match any".
#
# The ancestry gate is what makes it safe: if `master` carries a commit `main` does not
# (it did on 2026-11-02, from a merge commit dated 2026-10-30), master is NOT an ancestor of
# main and the mirror is skipped rather than force-pushed. Whether master is behind or ahead
# changes as other routines push, so NEVER hardcode the comparison here - let
# `git merge-base --is-ancestor` decide at run time.
if git rev-parse --verify --quiet origin/master >/dev/null 2>&1; then
  if git merge-base --is-ancestor origin/master origin/main; then
    if git push -q origin origin/main:master 2>/tmp/master.err; then
      echo "  master mirror: fast-forwarded to main ($(git rev-parse --short origin/main))"
    else
      echo "  master mirror: skipped (push rejected: $(head -1 /tmp/master.err | tr -d '\r'))"
    fi
  else
    echo "  master mirror: skipped (origin/master has commits main does not - not a fast-forward; resolve the divergence before mirroring)"
  fi
else
  echo "  master mirror: skipped (master has been retired)"
fi
```

If `${GITHUB_TOKEN}` is unset, you cannot audit. In that case write the status file with
`audit_status: skipped_no_token`, report `errors: 1`, and stop. Do not guess.

## STEP 3 — DECIDE WHAT SHOULD HAVE RUN

The audit covers the **previous US trading day**. Compute it in ET:

```bash
TODAY=$(TZ=America/New_York date +%Y-%m-%d)
# the day whose artifacts should have landed before this run
AUDIT_DATE=$(TZ=America/New_York date -d "yesterday" +%Y-%m-%d)
AUDIT_DOW=$(TZ=America/New_York date -d "yesterday" +%u)   # 1=Mon..7=Sun
echo "auditing $AUDIT_DATE (dow $AUDIT_DOW)"
```

**Weekend audit dates — audit the routines that ARE due on that weekend.**
If `$AUDIT_DATE` was a **Saturday or Sunday** (`$AUDIT_DOW` 6 or 7), there is no US *weekday*
session: the Mon-Fri routines (`1-5`) correctly did not run, and their gaps are
`weekend_no_us_session` (NOT `MISSING`).

But a routine whose OWN schedule fires on that weekend day IS due and MUST be audited on it —
its absence is `MISSING`, not `weekend_no_us_session`:

| Audited day | Routine that IS due | Schedule |
|---|---|---|
| Saturday (`$AUDIT_DOW` 6) | 06-pattern-study-backlog | `0 15 * * 6` |
| Sunday (`$AUDIT_DOW` 7) | 01-weekly-mcp-health-check | `0 2 * * 0` |
| Sunday (`$AUDIT_DOW` 7) | 14-macro-calendar-week-ahead | `0 15 * * 0` |
| Sunday (`$AUDIT_DOW` 7) | 22-weekly-market-recap-preview | `47 17 * * 0` |

**This is the failure mode that hid #14 for a whole cycle.** On Sunday 2026-10-25 the EU DST
end moved #14's Europe/Berlin `0 15 * * 0` slot from 13:00 UTC to **14:00 UTC** — the exact
minute cron #12's `0 10 * * 1-5` ET slot fired (10:00 ET = 14:00 UTC). Both routines live in
project 10636, push to the SAME `main` branch, and at that time #14's push block still used
`git init` + `git add -A` with **no fetch and no retry** and `git push ... | head -3`, which
takes `head`'s exit status (always 0) — so a REJECTED push reported success. #12's push
landed first (commit `1356a03`, 14:07:33 UTC); #14's push was rejected as non-fast-forward
and its artifact was never written to `origin/main`. `macro-calendar/2026-10-25-week-ahead.md`
exists in NO commit on ANY ref. Two lessons: (1) `weekend_no_us_session` applies ONLY to
routines that were NOT scheduled to fire on that weekday — check the "Fires on" column before
labelling anything; (2) a routine can fire, build its artifact, and still deliver nothing
because the push lost a race — a MISSING with no git ADD event anywhere is a push loss, not
a skip.

**SCHEDULE CHANGES IN EFFECT (apply the OLD schedule to older audit dates):**
- **2026-12-28** — #19 (earnings-reminder-daily) moved from `0 6 * * 1-5` to `30 3 * * 1-5`
  (06:00 -> 03:30 ET), out of the 05:00-10:00 ET Token Plan window. Same firing days and the same
  artifact path, so due-ness is unchanged for every audit date.
- **2026-10-29** — #15 (earnings-reaction-scanner) and #19 (earnings-reminder-daily) changed
  from `0 8 * * 1` / `0 6 * * 1` (Mondays only) to `0 8 * * 1-5` / `0 6 * * 1-5` (Mon-Fri).
  For `$AUDIT_DATE` **before 2026-10-29** those two were due ONLY on Mondays. A Tue-Fri gap
  before 2026-10-29 is `not_due`, NOT `MISSING`. From 2026-10-29 onward they are due Mon-Fri.
- **2026-10-29** — #16 (unusual-options-flow) moved from `30 16` to `35 16` (16:30 -> 16:35 ET)
  to clear a push race with #05. Same firing days, so due-ness is unchanged.
- **2026-10-29** — #22 (weekly-market-recap-preview) moved from `0 14 * * 6` (Sat) to
  `47 17 * * 0` (Sun 17:47 ET). Its **first fire under the new schedule is 2026-11-01**.
  Until 2026-11-01 it has never had a scheduled chance to run, so an empty `weekly/` is
  EXPECTED: report #22 as `not_yet_fired`, NOT `MISSING`. From 2026-11-02 onward a missing
  `weekly/2026-11-01-preview.md` IS `MISSING`.
- **2026-10-30 23:06 ET** — #07 (focus-rvol-09:45), #10 (breadth-snapshot), #12 (cross-asset-correlation),
  #17 (us-stocks-in-play) and #26 (agentic-pre-market-brief) moved from a daily schedule to
  weekday-only: `45 9 * * *` -> `45 9 * * 1-5`, `0 14 * * *` -> `0 14 * * 1-5`,
  `0 10 * * *` -> `0 10 * * 1-5`, `50 15 * * *` -> `50 15 * * 1-5`, `30 8 * * *` -> `30 8 * * 1-5`.
  They had no useful output on a closed weekend market. For `$AUDIT_DATE` **before 2026-10-31**
  those five were due EVERY day, so a weekend gap back then (2026-10-24, 2026-10-25) is `MISSING`,
  not `not_due`. From 2026-10-31 onward they are due Mon-Fri only and their weekend gaps are `not_due`.
- **2026-10-31, 05:40-09:08 ET** — a faulty fleet edit briefly set the day-of-week field of
  **fourteen** weekday routines to `1` (Mondays only) instead of `1-5`, while their prompts and
  this roster still said Mon-Fri. It was repaired the same day, **before Monday 2026-11-02**, so
  **no routine missed a fire** and no audit-date exception applies: every `$AUDIT_DATE` from
  2026-11-02 onward is judged against the roster table below. If a prompt's SCHEDULE block says
  `1-5` but the scheduler field says `1`, the SCHEDULE block and this roster are the contract.

- **2026-10-31 / 2026-11-02** — three routines were ADDED, so they cannot be audited for
  earlier dates. **#91 (schedule-drift-guard, `5 4 * * *`, daily)** was created 2026-10-31 and
  has **no artifact** — it is a self-check like #90, so list its schedule but never check a path
  for it. **#92a (preopen-catalyst-capture, 08:30)** and **#92b (the 09:50 checkpoint)** were
  created 2026-11-02; both write `preopen-feed/{date}-{HHMM}.jsonl`, so the expected paths are
  `preopen-feed/{date}-0830.jsonl` and `preopen-feed/{date}-0950.jsonl` — **the time is part of
  the filename**, and a missing file at the wrong checkpoint time is a near-miss, not a gap.
  All three have **first fire 2026-11-03**. For `$AUDIT_DATE` before 2026-11-03 they are
  `not_yet_fired`, NOT `MISSING`.

- **2026-11-05** — **#17 (us-stocks-in-play) moved from ONE fire a day to TWO**: its schedule
  changed from `50 15 * * 1-5` to `50 9,15 * * 1-5` America/New_York, so the same task now fires
  at **09:50 ET** (the `open` slot) and **15:50 ET** (the `preclose` slot). **The two slots write
  DIFFERENT files** and both rows are in the roster table below:
  - `us-stocks-in-play/{date}-open.md` — the `open` slot (09:50 ET)
  - `us-stocks-in-play/{date}.md` — the `preclose` slot (15:50 ET), **unchanged**

  **The `open` slot's FIRST FIRE is 2026-11-05.** For `$AUDIT_DATE` **before 2026-11-05** the
  open artifact is `not_yet_fired`, NOT `MISSING` — nothing was ever supposed to write it.
  From 2026-11-05 onward a missing `us-stocks-in-play/<date>-open.md` IS `MISSING`.

  **Both slots push with the SAME commit subject**, `cron 17 us-stocks-in-play <date>` (it is
  derived from the artifact path, and the path prefix is the same for both). That is deliberate:
  the near-miss triage greps `grep -E "^[0-9a-f]+ cron (#)?17 "`, so a MISSING open artifact is
  triaged as "routine ran, wrote `<other path>` instead" rather than "routine never ran" — which
  is the correct reading. **Do not "fix" this by giving the open slot a custom `--msg`.**

  The two path patterns are DISJOINT: the preclose regex requires the date to be followed
  immediately by `.md`, so `<date>-open.md` does not satisfy it, and vice versa.

**Holiday note:** on a US market holiday the weekday-only routines still fire (the scheduler
knows nothing about holidays) but may legitimately skip inside their own window check. A missing
artifact on a holiday is **not a failure** — it is either a `skipped_by_design` (STEP 4d: the
routine ran, declined, and left a skip marker) or a non-finding. The 2026 NYSE closures are in the
list below — check it before reporting a gap as a failure.

```
2025-01-01  2025-01-20  2025-02-17  2025-05-26
2025-06-19  2025-07-04  2025-09-01  2025-11-27
2025-12-25  2026-01-01  2026-01-19  2026-02-16
2026-05-25  2026-06-19  2026-07-03  2026-09-07
2026-11-26  2026-12-25  2027-01-01  2027-01-18
2027-02-15  2027-05-31  2027-06-18  2027-07-05
2027-09-06  2027-11-25  2027-12-24  2028-01-17
2028-02-21  2028-05-29  2028-06-19  2028-07-04
2028-09-04  2028-11-23  2028-12-25
```
(Half-days 07:00/13:00 ET are trading days and still report — do not skip them.)

## STEP 4 — CHECK EVERY ROUTINE

The roster below is the contract. For each routine, the expected artifact path is given with
`{date}` = `$AUDIT_DATE`. A routine is DUE if its schedule should have fired on `$AUDIT_DOW`
before this run; otherwise it is `not_due` and is not a gap.

| Routine | Schedule (ET) | Expected artifact on origin/main | Fires on |
|---|---|---|---|
| 01-weekly-mcp-health-check | `0 2 * * 0` | `mcp-health/{ISO-week}.md` | Sun |
| 19-earnings-reminder-daily | `30 3 * * 1-5` | `earnings/{date}-reminders.md` | Mon-Fri |
| 02-asia-pre-market-reactions | `30 6 * * 1-5` | `asia-pre-market/{date}.md` | Mon-Fri |
| 91-schedule-drift-guard | `5 4 * * *` | (no artifact — self-check routine) | every day |
| 90-delivery-auditor | `0 7 * * *` | (no artifact — this cron) | every day |
| 15-earnings-reaction-scanner | `0 8 * * 1-5` | `earnings/{date}-reactions.md` | Mon-Fri |
| 26-agentic-pre-market-brief | `30 8 * * 1-5` | `daily-briefs/{date}-pre-market.md` | Mon-Fri |
| 08-pre-market-gapper | `34 8 * * 1-5` | `daily-screens/{date}/pre-market-gapper.md` | Mon-Fri |
| 92a-preopen-catalyst-capture | `30 8 * * 1-5` | `preopen-feed/{date}-0830.jsonl` | Mon-Fri |
| 25-ntrt-gap-brief-daily | `45 8 * * 1-5` | `ntrt/{date}.md` | Mon-Fri |
| 26b-agentic-pre-market-brief-refresh | `20 9 * * 1-5` | `daily-briefs/{date}-pre-market-refresh.md` | Mon-Fri |
| 07-focus-rvol-09:45 | `45 9 * * 1-5` | `daily-screens/{date}/focus-rvol-snapshot.md` | Mon-Fri |
| 92b-preopen-catalyst-capture | `50 9 * * 1-5` | `preopen-feed/{date}-0950.jsonl` | Mon-Fri |
| 17-us-stocks-in-play-open | `50 9 * * 1-5` | `us-stocks-in-play/{date}-open.md` | Mon-Fri |
| 12-cross-asset-correlation | `0 10 * * 1-5` | `cross-asset/{date}.md` | Mon-Fri |
| 15b-earnings-reaction-settlement | `15 12 * * 1-5` | `earnings/{date}-reactions-settled.md` | Mon-Fri |
| 10-breadth-snapshot | `0 14 * * 1-5` | `daily-screens/{date}/breadth-snapshot.md` | Mon-Fri |
| 13-macro-calendar-midweek | `0 14 * * 3` | `macro-calendar/{date}-midweek.md` | Wed |
| 14-macro-calendar-week-ahead | `0 15 * * 0` | `macro-calendar/{date}-week-ahead.md` | Sun |
| 06-pattern-study-backlog | `0 15 * * 6` | `daily-screens/{date}/weekly-ipo.md` | Sat |
| 17-us-stocks-in-play | `50 15 * * 1-5` | `us-stocks-in-play/{date}.md` | Mon-Fri |
| 04-reversal-bullish-3:55 | `40 15 * * 1-5` | `daily-screens/{date}/reversal-bullish-3_55.md` (also historical `…3:55.md`) | Mon-Fri |
| 04b-reversal-bullish-settled | `25 16 * * 1-5` | `daily-screens/{date}/reversal-bullish-settled.md` | Mon-Fri |
| 20-eod-watchlist-csv | `0 16 * * 1-5` | `us-eod/{date}.csv` | Mon-Fri |
| 15c-earnings-reaction-bell | `5 16 * * 1-5` | `earnings/{date}-reactions-bell.md` | Mon-Fri |
| 05-eod-international-daily | `30 16 * * 1-5` | `international-eod/{date}` | Mon-Fri |
| 16-unusual-options-flow | `35 16 * * 1-5` | `options-flow/{date}.md` | Mon-Fri |
| 17b-us-stocks-in-play-settlement | `10 17 * * 1-5` | `us-stocks-in-play/{date}-settled.md` | Mon-Fri |
| 22-weekly-market-recap-preview | `47 17 * * 0` | `weekly/{date}-preview.md` | Sun |
| 09-daily-sweep-18:30 | `30 18 * * 1-5` | `daily-screens/{date}/daily-sweep.md` | Mon-Fri |
| 23-agentic-post-market-brief | `30 22 * * 1-5` | `daily-briefs/{date}-post-market.md` | Mon-Fri |
| 93-daily-desk-digest | `20 23 * * 1-5` | `daily-digest/{date}.md` | Mon-Fri |
| 94-weekly-cost-board | `0 6 * * 1` | `cost/{ISO-week}.md` | Mon |

**#17 has TWO rows** because it fires twice a day from one task: the `open` row (09:50 ET,
`us-stocks-in-play/{date}-open.md`) and the `preclose` row (15:50 ET, `us-stocks-in-play/{date}.md`).
Check **both** paths on a Mon-Fri audit date from 2026-11-05 onward, and judge each on its own
schedule. A routine with two rows is still ONE routine for near-miss triage: both slots push with
the subject `cron 17 us-stocks-in-play <date>`.

**Two rows have no path and must never be checked for one:** `90-delivery-auditor` and
`91-schedule-drift-guard` are self-checks — they report in the chat and push nothing to the
artifact branch. Their rows are in the table so their schedules stay tracked, and that is all.
Checking `origin/main:(no artifact …)` would report a false `MISSING` every single day.

For `01-weekly-mcp-health-check` the path uses the **ISO week** of `$AUDIT_DATE`, not the date:
`mcp-health/$(date -d "$AUDIT_DATE" +%G-W%V).md`. It also appends a row to
`mcp-health/ledger.md`; the weekly report file is the one to check. #01's push commit carries no
`cron <NN>` prefix (its deployed prompt does not specify a commit title), so when you need its
commit match `mcp-health` in the subject instead of the NN prefix. It writes those two files and
nothing else, so there is no near-miss variant to hunt for: if the weekly report is absent,
#01 did not deliver.

### 4z — RUN THE MEASUREMENTS FIRST (one script, one pass)

Everything the audit needs to MEASURE is deterministic: is the artifact on the branch, when
was it first added, how stale is the newest artifact of this routine, is the file a real
artifact or a stub. Do not compute that in bash loops — the 2026-11-12 fire did it by hand
with 27 `git ls-tree` walks and 21 `git log` walks, which is ~9 s of redundant git work and
~44 tool calls for a 245 s run. Run the engine; then JUDGE.

```bash
# the previous audit's status file - the history for the streak carry-forward (4c-3)
cd /workspace/.audit
git fetch -q origin audit/status || true
git show origin/audit/status:_audit/status.json > /workspace/.audit-prev-status.json 2>/dev/null \
  || echo "{}" > /workspace/.audit-prev-status.json

python3 /workspace/auditor_metrics.py \
    --date "$AUDIT_DATE" \
    --repo /workspace/.audit \
    --procedure /workspace/auditor-procedure.md \
    --ground-truth "$S" \
    --holidays /workspace/nyse-holidays.txt \
    --prior /workspace/.audit-prev-status.json \
    --json /workspace/_audit/metrics.json
```

It prints one row per roster row and writes the full table to `/workspace/_audit/metrics.json`:

| field | what it means |
|---|---|
| `state_hint` | `due` / `not_due` / `not_yet_fired` / `self_check` — the SCHEDULE says so, from the ground truth |
| `present` | the expected artifact is on `origin/main` right now |
| `near_miss` | the routine published a VARIANT path instead — the near-miss triage, already done |
| `delivery_latency_min` | minutes from the routine's scheduled fire to the commit that FIRST added its artifact |
| `last_delivered` / `age_days` / `stale` | the STEP 4b staleness check, per routine, with that routine's own tolerance |
| `health` | `ok` / `degraded` — a stub that carries a `fetch_failed` marker is NOT a delivery |
| `market_closed` | the audited date is an NYSE closure (from `nyse-holidays.txt`), so a gap is probably a skip by design |
| `roster_schedule_agreement` | whether this row's schedule is a compatible view of the ground truth's — the RAW pair, not a verdict: the detector owns the verdict (STEP 4e-2) |
| `notes` | a `STALE` line, and anything the MEASUREMENT found about this routine |
| `prior_streak` / `prior_latency_min` | the carry-forward from the previous audit |

The engine also writes two things that are NOT per-row, and they are the ones that end a
carried-forward gap (STEP 4c-3a):

| field | what it means |
|---|---|
| `prior_gaps[].path_present` | the artifact the PREVIOUS audit's gap names is on `origin/main` right now |
| `prior_gaps[].reconstruction` | that artifact declares itself a RECONSTRUCTION. The engine's marker set is the vocabulary the fleet actually writes, measured over every file on `origin/main` on 2026-11-22 (all 20 hits inspected by hand): `(reconstruction)`, `this is a reconstruction`, `reconstruction, produced`, `reconstruction produced`, `late reconstruction`, `replay - `, `delayed replay`. The WHOLE file is scanned, not just its head — a rebuild may declare itself in a source-health table far down the artifact (the 2026-11-20 earnings reminder declares itself 13.8 KB in, on line 179 of 227). Two phrases are deliberately NOT markers: the bare word `reconstruction` (which also covers "803 names reconstructed" and the settled pre-close boards' "This board is a reconstruction of a live session") and the LIVE screen's own disclaimer "not a reconstruction" |
| `path_presence` | every path the engine measured, and whether it is on `origin/main` — the gate's cross-check (STEP 6b) that a gap never names an artifact that is already there |

**The engine measures; you judge.** It cannot see a session's `status_message`, a skip marker,
a platform error or the run records — so the STATE, the CAUSE and the STORY still come from
STEP 4c. What it removes is every hand-rolled loop.

**If the engine cannot run** (fetch failed, parse error), say so once (`errors: 1`) and fall
back to the per-routine loops in STEP 4 / 4b below. Never report the fleet as clean because a
measurement failed.

### 4a — DELIVERY LATENCY: the artifact's push time vs the fire's scheduled time

**A routine's run record CANNOT tell you when the work happened.** `started_at_ms` and
`finished_at_ms` measure the platform DISPATCHING the prompt to the agent — about one second —
not the agent doing the work. On 2026-11-05 cron #26's 08:30 ET fire closed in 1.288 s with
`status: 1`, and its artifact did not appear until 21.4 hours later. A fire that was blocked and
then resumed is INDISTINGUISHABLE from a healthy one in the run records. The only honest measure
of latency is the artifact's own push time against the fire's scheduled time.

You already cloned the outputs repo in STEP 2, so this costs one `git log` per due routine:

```bash
# the commit that ADDED the audited artifact — the FIRST delivery, because a later
# fix-forward does not change when the routine first published
git log --diff-filter=A --format=%ct -- "$ARTIFACT_PATH"
```

Subtract the routine's scheduled fire time on `$AUDIT_DATE` (the roster table's ET time, in
`America/New_York` on that date) and convert to minutes. That is `delivery_latency_min`.

- **≤ 45 minutes → `delivered`.** This is the default allowed latency for the whole fleet,
  measured across 2026-11-04 → 2026-11-08: the slowest HEALTHY routine landed 32 minutes after
  its schedule (#17's preclose slot), and #10 — which fires at 14:00 ET — landed at 14:07.
- **> 45 minutes → `delivered_late`.** The artifact IS on the branch, so this is NOT `missing`;
  it is a finding. The routine MUST also carry a `stalled` gap line naming the cause, and the
  routine's state in the status file MUST be `delivered_late`.
- **THE ALLOWED VALUE IS PER ROUTINE, NOT ONE GLOBAL NUMBER.** Read
  `tools/auditor-contract.json` → `latency.per_routine_allowed_minutes` FIRST: a routine named
  there uses ITS value; every other routine uses `latency.default_allowed_minutes` (45). The
  gate (C17) checks your `delivered` / `delivered_late` call against the same map, so the two
  cannot disagree.
- **A routine that is chronically slower than 45 minutes** needs its own allowed value named in
  `tools/auditor-contract.json` (`latency.default_allowed_minutes` is the default) — never widen
  the global number to hide one slow routine.
- **CHRONIC LATE — report it, do not absorb it.** Compare the routine's latency with its own
  last 3 due days (the `audit/status` branch is the history). A routine over the allowance on
  **≥ 2 of its last 3 due days** is chronically late: put the count in the `stalled` gap's
  detail ("3rd late day in 4 — chronically slow, recommended allowance 55 min in
  `latency.per_routine_allowed_minutes`, or optimise the routine") and recommend the value.
  You do NOT widen the allowance yourself — that is the operator's call.
  Measured 2026-11-12: cron #20 ran 42.7 → 50.5 → 46.1 min over 11-09/10/11, so the single
  45-minute default made it flap between `delivered` and `delivered_late` on noise.

**Publish the latency for EVERY due routine**, not only the late ones: `delivery_latency_min`
is a required field on every entry of the status file's `routines` map — a number for a routine
that delivered, `null` for one that did not. The gate fails the audit if a `delivered_late`
routine has no `stalled` gap line, or if a `stalled` gap line names a routine that is not
`delivered_late`.

**Naming the cause.** `delivered_late` is a MEASUREMENT; the cause says WHY. Read the fire's run
record (`cron_read view=runs`) and that session's last message:

- the session's last message is `42212: Token Plan usage limit reached … (2056)` → `quota_2056`;
- the session shows a platform error or never started → `platform_500`;
- the run was cut off and only completed later → `timeout`;
- the push lost a race and a later attempt landed it → `push_failure`;
- the session was resumed from an earlier fire → `delayed_replay`;
- **the turn completed normally and was simply slow** → `slow_run`. This is a real answer, not a
  cop-out: "the platform blocked it" and "the routine is slow" need different fixes, so say
  which one the evidence supports. Never invent a token.

**RECONSTRUCTED ARTIFACTS — a file that exists but was not produced by that date's run.**
`options-flow/2026-10-19.md` and `options-flow/2026-10-26.md` are reconstructions, not runs.
Both dates were due and both lost their scheduled run:

- **2026-10-19** — the 16:30 ET fire FAILED at the platform level: status 2,
  `CRON_EXECUTION_FAILED`, `[1406010011]:explicit model is not registered. cause: <nil>`. No
  session ever started.
- **2026-10-26** — the fire ran and the routine declined it. The task's schedule was 22:30 ET
  while its own `MARKET_HOURS_ONLY=true` window check demanded 09:00–16:00 ET, so the prompt
  exited `out-of-window: outside market hours (hour=22, expected 09-16 ET)` at 22:33 ET and
  pushed nothing. The same schedule-versus-gate contradiction was repaired on 2026-10-27 by
  moving the task to 16:35 ET.

Each file carries the **aggregate** layer (per-underlying option volume from Cboe's historical
options-data service, market-wide call/put and open interest from Cboe's daily market
statistics, underlying closes from Yahoo) and **no strike-level V/OI table at all** — expired
chains are not served by any reachable source. When either date falls in an audit window, label
it `reconstructed` and state the cause. Do not report either as `MISSING`: the path exists.

- **2026-11-11** (cron #13's midweek calendar, `macro-calendar/2026-11-11-midweek.md`) — the
  14:00 ET fire died at the platform level before doing any work: the session's last message is
  `[Error] Connection error.`, `finish_reason: error`, and `usage.total_tokens == 0`, so no title
  was set, no artifact was written and no commit was made. The routine itself is healthy (task
  `457174550757502`, enabled, `0 14 * * 3`; its skill fetch and its window check both pass for
  the next fire). The artifact was REBUILT on 2026-11-17 from the archival sources in this repo —
  the 2026-11-08 week-ahead (which carries every Nov 11/12/13 row with its prior and its
  consensus) and the 2026-11-10 briefs (which carry the CPI actual) — and it says so in its own
  title and in its section 0. So it is a `reconstructed` artifact, not a MISSING one.

**WRITTEN_OFF — gaps the operator has accepted. Do NOT report these again.**
`WRITTEN_OFF="14-macro-calendar-week-ahead:2026-10-25"`
Format is `<routine>:<date>`. A gap whose routine AND date both match an entry here is **not a
finding**: record it in the top-level `written_off` array and move on. The operator accepted
this one deliberately. `WRITTEN_OFF` is a specific accepted gap; `not_yet_fired` (below) is a
routine whose current task has not yet had a fire opportunity. They are different things.

Check each expected path with `git cat-file -e`:

```bash
cd /workspace/.audit
for p in "asia-pre-market/$AUDIT_DATE.md" "earnings/$AUDIT_DATE-reminders.md"; do
  if git cat-file -e "origin/main:$p" 2>/dev/null; then echo "ok      $p"; else echo "MISSING $p"; fi
done
```

The `international-eod/{date}` path is a DIRECTORY of per-region CSVs — check that the
directory exists and contains at least one `.csv`; if it exists but is empty, that is
`present_but_empty` (a degraded run wrote a stub), which still needs reporting.

**Near-miss triage — do this for every `MISSING`.** A `MISSING` path does not always mean the
routine did not run: it may have written its artifact under a slightly different name (cron #10
wrote `breadth.md` while this table expected `breadth-snapshot.md`, and the routine looked
"broken" for days). Before reporting `MISSING`, establish whether **that routine** pushed
anything for `$AUDIT_DATE` — attribute by COMMIT, never by directory.

**Do NOT hunt for a near-miss by listing the output directory.** Several routines share one
directory: `daily-screens/{date}/` holds files from #04, #06, #07, #09 and #10. On 2026-10-29
#07's `focus-rvol-snapshot.md` was missing while #09's `focus.md` sat in the same directory — a
directory listing would have reported "routine ran, wrote focus.md instead", which is false: #07
pushed nothing that day. Attribute by the routine's OWN commit instead:

```bash
cd /workspace/.audit
# usage: triage.sh <NN> <AUDIT_DATE>
# NN = the two digits at the start of the routine's name in the roster table (07, 25, 09, ...)
NN="$1"; AUDIT_DATE="$2"
git log --format="%h %s" origin/main --grep="$AUDIT_DATE" \
  | grep -E "^[0-9a-f]+ cron (#)?$NN " | head -5
```

Every routine's push commit is titled `cron <NN> <name> <date>` (a couple use `cron #<NN>`), so
this returns the commits that routine made on the audited date — and only those.

- **The routine pushed something for `$AUDIT_DATE`** → it ran and wrote to a different path.
  Report the gap with that near-miss named — "routine ran, wrote `<path>` instead of `<path>`" —
  because the fix is a path correction, not a re-run. List what it actually wrote with
  `git show --stat <sha>`.
- **The routine pushed nothing for `$AUDIT_DATE`** → it genuinely did not deliver. Say exactly
  that, and never name another routine's file as a near-miss.

## STEP 4b — STALE-ROUTINE CHECK (catches routines that never fire)

The check in STEP 4 is **relative to the audited day**. It answers "did today's due routines
land?" and is therefore blind to a routine whose schedule is wrong in a way that makes it *never*
due on the days the auditor looks. Cron #22 ran for months with a schedule that contradicted its
own window check: it skipped every single fire and produced no artifact, and the auditor never
flagged it because on the audited day it was simply `not_due`. (#22's schedule has since been
fixed to `47 17 * * 0`; its first fire under the new schedule is 2026-11-01 — see the SCHEDULE
CHANGES block. Before that date an empty `weekly/` is expected, not a finding.)

This step closes that hole. It is **absolute**, not relative: for every routine in the roster,
find the most recent artifact that exists on `origin/main`, and compare its date against the
routine's own schedule. A routine that should have produced something in the last N days but whose
newest artifact is older than that is **stale** — regardless of whether it was due on
`$AUDIT_DATE`.

```bash
cd /workspace/.audit
# ONE tree listing, reused by every routine. The loop below used to call
# `git ls-tree -r --name-only origin/main` INSIDE the loop: 27 full walks of a
# 1,936-file tree for one audit (measured 2026-11-12). List it once, grep it.
git ls-tree -r --name-only origin/main > /workspace/.audit-tree.txt
# Each entry is: routine|path-regex|tolerance-days
# The path regex is ANCHORED to the real artifact layout on origin/main - a loose
# substring match silently matches nothing and reports a healthy routine as NEVER_DELIVERED.
# tolerance: 5 = daily or Mon-Fri routine (covers a Fri->Mon weekend gap)
#            7 = weekly routine (01 Sun, 06 Sat, 13 Wed, 14 Sun, 22 Sun)
# Why 7 and not 9: a weekly routine fires every 7 days and this audit runs DAILY, so a
# healthy weekly routine's age oscillates 0,1,2,3,4,5,6 and NEVER exceeds 6. A tolerance of
# 7 therefore cannot false-positive on a healthy weekly routine, while a MISSED fire shows
# up as age 8 one day later. A tolerance of 9 delayed every weekly finding by 3 days - that
# is how #14's missed Sunday 2026-10-25 stayed invisible for a whole cycle.
# Do NOT collapse this to one global tolerance: a single global 5 flags every weekly
# routine as stale on the sixth day after its last run - a guaranteed false positive.
# A routine whose CURRENT schedule has not reached its first fire yet is EXPECTED to be
# absent. That is `not_yet_fired`, not a finding. Keep this list in sync with the
# SCHEDULE CHANGES block above; it is empty for every routine that has already fired.
# 14-macro-calendar-week-ahead is here for the same reason as 22: its live task
# (457172664209611) was created 2026-10-28 02:09 ET, AFTER the last Sunday (2026-10-25),
# so it has had ZERO scheduled fire opportunities and cron_read view=runs returns 0 runs.
# Its first fire is 2026-11-01 15:00 ET. The 2026-10-25 miss under the PRIOR task
# instance is a SEPARATE historical gap (a lost push race) and is not a stale finding.
# VERIFICATION DEADLINE: if macro-calendar/2026-11-01-week-ahead.md is absent after
# 2026-11-01 16:00 ET, that IS this failure mode recurring and must be escalated.
NOT_YET_FIRED="22-weekly-market-recap-preview:2026-11-01 14-macro-calendar-week-ahead:2026-11-01 91-schedule-drift-guard:2026-11-03 92a-preopen-catalyst-capture:2026-11-03 92b-preopen-catalyst-capture:2026-11-03 17-us-stocks-in-play-open:2026-11-05 15b-earnings-reaction-settlement:2026-11-11 93-daily-desk-digest:2027-01-01 94-weekly-cost-board:2027-01-04"
for entry in \
  "01-weekly-mcp-health-check|^mcp-health/[0-9]{4}-W[0-9]{2}\.md$|7" \
  "02-asia-pre-market-reactions|^asia-pre-market/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$|5" \
  "19-earnings-reminder-daily|^earnings/[0-9]{4}-[0-9]{2}-[0-9]{2}-reminders\.md$|5" \
  "15-earnings-reaction-scanner|^earnings/[0-9]{4}-[0-9]{2}-[0-9]{2}-reactions\.md$|5" \
  "15b-earnings-reaction-settlement|^earnings/[0-9]{4}-[0-9]{2}-[0-9]{2}-reactions-settled\.md$|5" \
  "15c-earnings-reaction-bell|^earnings/[0-9]{4}-[0-9]{2}-[0-9]{2}-reactions-bell\.md$|5" \
  "26-agentic-pre-market-brief|^daily-briefs/[0-9]{4}-[0-9]{2}-[0-9]{2}-pre-market\.md$|5" \
  "08-pre-market-gapper|^daily-screens/[0-9]{4}-[0-9]{2}-[0-9]{2}/pre-market-gapper\.md$|5" \
  "25-ntrt-gap-brief-daily|^ntrt/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$|5" \
  "26b-agentic-pre-market-brief-refresh|^daily-briefs/[0-9]{4}-[0-9]{2}-[0-9]{2}-pre-market-refresh\.md$|5" \
  "07-focus-rvol-09:45|^daily-screens/[0-9]{4}-[0-9]{2}-[0-9]{2}/focus-rvol-snapshot\.md$|5" \
  "92a-preopen-catalyst-capture|^preopen-feed/[0-9]{4}-[0-9]{2}-[0-9]{2}-0830\.jsonl$|5" \
  "92b-preopen-catalyst-capture|^preopen-feed/[0-9]{4}-[0-9]{2}-[0-9]{2}-0950\.jsonl$|5" \
  "12-cross-asset-correlation|^cross-asset/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$|5" \
  "10-breadth-snapshot|^daily-screens/[0-9]{4}-[0-9]{2}-[0-9]{2}/breadth-snapshot\.md$|5" \
  "13-macro-calendar-midweek|^macro-calendar/[0-9]{4}-[0-9]{2}-[0-9]{2}-midweek\.md$|7" \
  "14-macro-calendar-week-ahead|^macro-calendar/[0-9]{4}-[0-9]{2}-[0-9]{2}-week-ahead\.md$|7" \
  "06-pattern-study-backlog|^daily-screens/[0-9]{4}-[0-9]{2}-[0-9]{2}/weekly-ipo\.md$|7" \
  "17-us-stocks-in-play|^us-stocks-in-play/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$|5" \
  "17-us-stocks-in-play-open|^us-stocks-in-play/[0-9]{4}-[0-9]{2}-[0-9]{2}-open\.md$|5" \
  "04-reversal-bullish-3:55|^daily-screens/[0-9]{4}-[0-9]{2}-[0-9]{2}/reversal-bullish-3[:_]55\.md$|5" \
  "04b-reversal-bullish-settled|^daily-screens/[0-9]{4}-[0-9]{2}-[0-9]{2}/reversal-bullish-settled\.md$|5" \
  "20-eod-watchlist-csv|^us-eod/[0-9]{4}-[0-9]{2}-[0-9]{2}\.csv$|5" \
  "05-eod-international-daily|^international-eod/[0-9]{4}-[0-9]{2}-[0-9]{2}/[a-z]{2}(-[a-z]{2})?\.csv$|5" \
  "16-unusual-options-flow|^options-flow/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$|5" \
  "22-weekly-market-recap-preview|^weekly/[0-9]{4}-[0-9]{2}-[0-9]{2}-preview\.md$|7" \
  "09-daily-sweep-18:30|^daily-screens/[0-9]{4}-[0-9]{2}-[0-9]{2}/daily-sweep\.md$|5" \
  "23-agentic-post-market-brief|^daily-briefs/[0-9]{4}-[0-9]{2}-[0-9]{2}-post-market\.md$|5" \
  "93-daily-desk-digest|^daily-digest/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$|5" \
  "94-weekly-cost-board|^cost/[0-9]{4}-W[0-9]{2}\.md$|7" ; do
  routine="${entry%%|*}"; rest="${entry#*|}"; pat="${rest%%|*}"; tol="${rest##*|}"
  firstfire=""
  for nf in $NOT_YET_FIRED; do
    if [ "${nf%%:*}" = "$routine" ]; then firstfire="${nf##*:}"; fi
  done
  if [ -n "$firstfire" ] && [ "$(date -d "$AUDIT_DATE" +%s)" -lt "$(date -d "$firstfire" +%s)" ]; then
    echo "ok     $routine  not_yet_fired (first fire $firstfire - not a finding)"
    continue
  fi
  last=$(grep -E "$pat" /workspace/.audit-tree.txt \
         | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{4}-W[0-9]{2}' | sort -u | tail -1)
  # A WEEK token names the ISO week of the Sunday the routine ran. Jan 4 of a year always falls
  # in ISO week 1, so the Sunday of week w is Jan 4 + (w-1)*7 days. Plain date arithmetic only:
  # `date -d "2026-W44"` is not portable and fails on some coreutils builds.
  case "$last" in
    *-W*) last=$(date -d "$(date -d "${last%%-W*}-01-04" +%F) +$(( (${last##*-W} - 1) * 7 )) days" +%F) ;;
  esac
  if [ -z "$last" ]; then
    echo "STALE  $routine  NEVER_DELIVERED  (no artifact matching '$pat' on origin/main)"
  else
    age=$(( ( $(date -d "$AUDIT_DATE" +%s) - $(date -d "$last" +%s) ) / 86400 ))
    if [ "$age" -gt "$tol" ]; then
      echo "STALE  $routine  last=$last  age=${age}d  (>$tol)"
    fi
  fi
done
```

**How to read the output:**
- `not_yet_fired (first fire <date>)` — the routine's current schedule has not reached its
  first fire yet. Expected, NOT a finding, and not a gap. (#22 and #14 before 2026-11-01.)
- `NEVER_DELIVERED` — the routine has produced nothing at all, ever, AND its first fire date
  has already passed. **Report it as `MISSING`**, not as a separate label: a routine that
  has had its chance and produced no artifact IS missing.
- `last=... age=Nd` — the routine produced something once, then stopped. Also report as `MISSING`
  with the last date included, so the operator can see *when* it went quiet.
- Nothing printed — the routine is within tolerance. Not a finding.

**Cadence:** the threshold is PER ROUTINE and is carried in the third field of each entry above
(`routine|path-regex|tolerance`). Daily and Mon-Fri routines use **5** (which covers a Fri->Mon
weekend gap); the weekly routines (01 Sun, 06 Sat, 13 Wed, 14 Sun, 22 Sun) use **7** — a healthy weekly
routine's age oscillates 0..6 because this audit runs daily, so 7 can never false-positive and a
missed fire appears as age 8 one day later. A routine listed as "every day" uses **5** — it
fires seven days a week, so a gap of more than 5 days is never legitimate.
**Do not collapse this back to one global tolerance value.** A single global 5 flags every
weekly routine as stale on the sixth day after its last run — a guaranteed false positive that
would train the operator to ignore this check.
The path regexes are ANCHORED to the real layout on `origin/main`, because a loose substring
match matches nothing and reports a healthy routine as `NEVER_DELIVERED`. If a routine starts
writing somewhere new, fix the regex in this prompt rather than loosening it to a substring.

**Interaction with STEP 4:** the two checks are complementary, not redundant. STEP 4 finds
"due today, did not land" (a delivery or push failure). STEP 4b finds "not landing for days"
(a schedule or window-check failure). A routine can fail either way independently. Report both.

## STEP 4c — DIAGNOSE A GAP (why did the routine not deliver?)

A `MISSING` artifact has at least three very different causes, and the operator needs the right
one. Do NOT stop at "MISSING" — name the cause in the gap's reason.

**How to get it:**

```bash
# 1. the run that was supposed to fire for $AUDIT_DATE, and the session it created
#    (cron_read view=runs needs the task_id; cron_read view=list gives the task_id map)
# 2. that session's status_message:
session_list agent_name="Mavis" limit=100
```

`session_list` returns every recent conversation with its `title`, `status` and `status_message`.
A healthy run has `status_message: ""`. A run killed by the billing quota carries
`"The Token Plan usage limit has been reached ... (2067)"`.

**Two ways to read a session's `status_message`.** `session_list agent_name="Mavis" limit=100`
returns every recent conversation with its `title`, `status` and `status_message` in ONE call —
use it to scan several routines at once. `session_get session_id=<id>` reads ONE session
directly and is the precise path when you already have the id from `cron_read view=runs`; pass
the id **UNQUOTED - as a JSON number, not a string** (measured 2026-11-12: the host parses
a numeric-looking STRING into a number and then fails its own type check with
`/session_id: Expected string`; passing the id unquoted works for `session_get` AND
`session_messages`). The old instruction here said "quoted string (verified working
2026-11-02)" - it is inverted now, and following it costs three failed calls per gap.
`session_update` and
`session_messages` still reject a numeric id. (`cron_read`'s `task_id` is not affected — numeric
task ids pass fine.)

### 4c-0 — IS THE ROSTER TABLE STILL TRUE?

The roster table below is a **copy**, and it is this auditor's only statement of what should have
run. The live scheduler is NOT the reference — a web-GUI save can collapse its day-of-week field
(cron #91 `schedule-drift-guard` repairs that at 04:05 ET, before this audit runs). **The ground
truth is the reference:** `tools/schedule-ground-truth.json` in `karizaco/maxhermes-migration`,
rebuilt from `migration-state.json` (the original local cron list).

```bash
# --- fetch the auditor's tool set (ground truth + contract + detectors) ---
# The CONTENTS API is authoritative and is NOT CDN-cached. The two CDNs cache `main`
# independently: measured 2026-11-04, raw.githubusercontent served a STALE blob for >17
# minutes after a push while jsDelivr was fresh. The OLD `[ -s file ] || curl` loop could
# NEVER reach its fallback - the first successful download satisfied the guard, so the
# second URL was DEAD CODE. Now all three are tried, and a 404 body (non-empty JSON) is
# rejected on its BODY, not on its byte count.
#
# SIX files, one loop:
#   schedule-ground-truth.json  - the schedules of record (STEP 4c-0, STEP 4e)
#   auditor-contract.json       - THE contract: states, causes, digest templates
#   auditor_roster_check.py     - the live-vs-ground-truth roster detector (STEP 4e)
#   gen_roster.py               - the roster GENERATOR's ARTIFACTS map (STEP 4e-2)
#   deploy_prompts.py           - the deploy harness's task map (STEP 4e-2)
#   auditor_metrics.py          - the MEASUREMENT engine (STEP 4z)
# They are fetched at RUN time, so a fix to any of them lands on the next fire with no
# redeploy and no prompt drift.
#
# The GATE (`check_auditor_contract.py`) is NOT one of those six: it is fetched
# separately, under its own marker, below.
for F in schedule-ground-truth.json auditor-contract.json auditor_roster_check.py \
         gen_roster.py deploy_prompts.py auditor_metrics.py; do
  D=/workspace/$F
  for U in \
    "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/$F?ref=main" \
    "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/$F" \
    "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/$F" ; do
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
    if [ -s "$D.tmp" ] && ! head -c 200 "$D.tmp" | grep -q '"message"'; then
      mv -f "$D.tmp" "$D"; break
    fi
    rm -f "$D.tmp"
  done
  [ -s "$D" ] || echo "fetch FAILED: $F"
done

# --- fetch the GATE on this run's own output, under its capability marker ---
# `check_auditor_contract.py` is the gate on THIS run's own output (STEP 6b), and it is
# fetched SEPARATELY from the loop above on purpose: a bare download can hand back an
# OLDER gate that checks fewer rules and reports a broken digest clean. The CDNs cache
# `main` independently (measured 2026-11-04: raw.githubusercontent served a stale blob for
# >17 minutes after a push while the contents API was fresh). So the gate is demanded by
# its marker and a copy that does not carry it is REJECTED - the same rule every other
# gate in this fleet is fetched under.
C=/workspace/check_auditor_contract.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/check_auditor_contract.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/check_auditor_contract.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/check_auditor_contract.py" ; do
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$C.tmp" "$U" 2>/dev/null
  else
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$C.tmp" "$U" 2>/dev/null
  fi
  if [ -s "$C.tmp" ] && ! head -c 200 "$C.tmp" | grep -q '"message"' \
     && grep -q 'CHECKER_VERSION: auditor-contract-2026-12-20.1' "$C.tmp" 2>/dev/null; then
    mv -f "$C.tmp" "$C"; break
  fi
  rm -f "$C.tmp"
done
if [ ! -s "$C" ] || ! grep -q 'CHECKER_VERSION: auditor-contract-2026-12-20.1' "$C" 2>/dev/null; then
  echo "check_auditor_contract.py: UNAVAILABLE (no copy carrying CHECKER_VERSION: auditor-contract-2026-12-20.1)"
  # THIS audit is the fleet's observer: a run that publishes nothing leaves the operator
  # blind, and this procedure's own contract says to publish anyway and report errors: 1.
  # So the gate is NOT run from a stale copy - the copy is REMOVED here, and STEP 6b
  # skips the gate instead. The difference that matters: a stale gate reports a broken
  # digest CLEAN, which is the failure this whole pass exists to stop.
  rm -f "$C" "$C.tmp"
  echo "contract-check: NOT RUN - publish the audit anyway and report errors: 1"
fi

# `auditor_metrics.py` IMPORTS `auditor_roster_check.py` - the cron semantics live in
# ONE place, so "when does this schedule fire" cannot mean two different things in two
# files of the same audit. A failed fetch of the detector therefore takes the ENGINE down
# too: if you see "fetch FAILED: auditor_roster_check.py", the engine cannot run either,
# and you must say so once (`errors: 1`) and fall back to the hand-rolled loops.

# The NYSE closure calendar lives with the SHARED helpers, not in tools/. It is what
# tells the auditor that a gap on a holiday is a skip by design and not a failure -
# so the measurement engine needs it in the sandbox too.
H=/workspace/nyse-holidays.txt
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/nyse-holidays.txt?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/nyse-holidays.txt" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/nyse-holidays.txt" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$H.tmp" "$U" 2>/dev/null
  if [ -s "$H.tmp" ] && ! head -c 200 "$H.tmp" | grep -q '"message"'; then
    mv -f "$H.tmp" "$H"; break
  fi
  rm -f "$H.tmp"
done
[ -s "$H" ] || echo "fetch FAILED: nyse-holidays.txt (a gap on a holiday will look like a failure)"

S=/workspace/schedule-ground-truth.json
```

**The DETECTOR owns this comparison** (STEP 4e-2): it compares this table's `Schedule (ET)`
column against the ground truth as SLOT SETS, so it also catches a table that DROPS one of a
two-slot routine's slots — a row-by-row reading cannot see that. Publish the detector's line and
do NOT publish a second line for the same drift: one defect, one gap line.

If the detector could not be fetched or could not run, compare the rows by hand and publish each
disagreement in the contract's EXACT gap form:

    gap: <routine> roster_desync cloud-prompts/_shared/auditor-procedure.md — cause=cron_update_failed age_h=0 — <detail>

`<routine>` is this table's own name for the routine, `<detail>` says what the table says and what
the ground truth says. The label is lowercase (`roster_desync`) and the path is the FILE that
disagrees — one whitespace-free token. A hand-written line in any other shape does not parse and
the gate (STEP 6b) rejects the audit.

A `roster_desync` is a finding even when no artifact is missing: every due/not_due decision made
from a stale table is suspect. If the ground truth cannot be fetched, say so once (`errors: 1`)
and carry on with the table — never guess a schedule.

Also remember: `status: 1` on a run in `cron_read view=runs` is only the TRIGGER outcome — it
means the run was dispatched, not that the session succeeded. `status: 2` on a session means the
session ended in an error; `status: 0` is a healthy session.

Classify every gap with its cause:

| Evidence | Cause | Report as |
|---|---|---|
| No run at all for that routine on `$AUDIT_DATE`, and no session with that routine's title | it never fired | `MISSING` — reason: never fired |
| A session for that routine on `$AUDIT_DATE` whose `status_message` contains `2067` or `2056` | the Token Plan quota wall | `MISSING` — reason: quota exhausted (2067) / quota window exhausted (2056) |
| A session for that routine on `$AUDIT_DATE` with a different non-empty `status_message` | the run failed | `MISSING` — reason: <that message> |
| A healthy session, but the routine's own commit is absent for `$AUDIT_DATE` | the push silently failed | `MISSING` — reason: push failed (session healthy) |

Only the third and fourth cases are a bug in the routine itself. A quota death is a billing
problem, and a routine that never fired is usually a scheduler problem — say which, because the
fix is different.

### 4c-1 — THE CAUSE VOCABULARY (closed)

Every gap line names a cause from this CLOSED list, as a token:

<!-- AUDITOR-CONTRACT-CAUSES
platform_500 connection_error timeout quota_2056 quota_2067 push_failure delayed_replay not_yet_fired skipped_by_design cron_update_failed slow_run never_fired
-->

<!-- AUDITOR-CONTRACT-STATES
delivered delivered_late missing not_yet_fired skipped_by_design written_off not_due
-->

<!-- AUDITOR-CONTRACT-HYGIENE
detail_max_chars=480
status_detail_max_chars=4000
forbidden_detail_patterns=placeholder_clock placeholder_date
detail_must_be_excerpt_of_status=true
no_prose_lines=true
first_line_must_be_summary=true
-->

| Cause | Meaning |
|---|---|
| `platform_500` | The platform itself failed the fire (HTTP 500 / `CRON_EXECUTION_FAILED` / no session ever started). |
| `connection_error` | The platform's transport to the model failed mid-fire. Evidence: the session's last message is `[Error] Connection error.`, `finish_reason: "error"`, and `usage.total_tokens == 0` — the model call never completed, so the routine did NO work (no title set, no artifact, no commit). NOT a quota wall (no 2056/2067), NOT a push loss (nothing was ever staged), NOT the routine's logic (it never ran). The fix is a re-run, not a code change. Measured 2026-11-12 on cron #13's 2026-11-11 14:00 ET fire. |
| `timeout` | The run exceeded its time budget and was cut off before it could write or push. |
| `quota_2067` | The Token Plan usage limit was reached and credit auto-consumption was OFF — a BILLING wall, not a code bug. |
| `quota_2056` | The Token Plan **5-hour usage window** was exhausted (error 2056, surfaced by the platform as 42212). The fire's FIRST model call was rejected, so the turn died and could only be resumed in place later — the run record still says `status: 1` and ~1 s. The window ROLLS from the account's first use. Measured 2026-11-20: cron #10's 14:00 ET fire ended `status: 2` with a `status_message` naming the 2056 limit, one assistant turn at `finish_reason: error` and `usage.total_tokens == 0` — no artifact, no commit, nothing on `origin/main`. It is a MISSING cause exactly like `quota_2067`, and the contract's `label_causes` map now gives the two Token Plan walls the SAME label set (`stalled`, `MISSING`, `reconstructed`, `never_delivered`) — before 2026-11-22 only `stalled` accepted `quota_2056`, and the 2026-11-20 audit could not publish its own truthful finding (three C05 violations). |
| `push_failure` | The run was healthy and the artifact was built, but the push never landed (a lost race, a non-fast-forward, a staging abort). The artifact was NOT delivered. |
| `delayed_replay` | The fire was dispatched for an earlier date and resumed late; the artifact was rebuilt for the ORIGINAL date. |
| `not_yet_fired` | The routine's current schedule had not reached its first fire at the audited date. |
| `skipped_by_design` | The routine ran and correctly wrote nothing (holiday window, fail-closed key, out-of-window). |
| `cron_update_failed` | A `cron_update` meant to change the routine's schedule or prompt did not land. |
| `slow_run` | The turn completed normally but later than the routine's allowed latency, and no platform failure is evidenced — the routine is slow, not blocked. |
| `never_fired` | The scheduler never dispatched the routine on a day its own schedule said it should fire. |

**A gap line with an empty reason is a FAILED AUDIT: `errors: 1`, not `errors: 0`.** A
cause that is not on the list is also a failed audit — extend the list in
`tools/auditor-contract.json` (and the inline copy above) rather than inventing a token.

The canonical contract — states, causes, the label/cause pairs, the digest templates and
the status schema — is `tools/auditor-contract.json`, fetched at RUN time above. The
inline copy in this section is the FALLBACK for a failed fetch; the gate (STEP 6b) fails
the audit if the two ever disagree.

### 4c-2 — HOW OLD IS THE GAP? (`gap_age_hours`)

A gap that is twenty minutes old and a gap that is three days old need different urgency,
and the old digest could not tell them apart. Publish the age of every gap in HOURS and
carry it in the status file:

    gap_age_hours = (the audit run's instant − the routine's MISSED FIRE INSTANT on $AUDIT_DATE) / 3600

The missed fire instant is the routine's own scheduled ET time on the audited date — read it
from the ground truth, never from the wall clock. Round to one decimal. For a `reconstructed`
artifact it is the same instant: the original scheduled fire that was lost.

### 4c-3 — HOW MANY FIRES IN A ROW? (`streak`)

One missed fire is noise. Three in a row is a dead routine, and that is the finding the
operator actually needs.

- `streak` counts **consecutive DUE fires missed**, per routine.
- Carry it forward from the PREVIOUS status file — the `audit/status` branch is the
  history: `+1` when the routine is MISSING this cycle, `0` when it is delivered, and
  **UNCHANGED when the routine was not due on the audited day**. A routine that is not due
  must never reset its own streak.

```bash
# the previous audit's streaks, for the carry-forward
cd /workspace/.audit
git fetch -q origin audit/status || true
git show origin/audit/status:_audit/status.json 2>/dev/null \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print(json.dumps({k:v.get('streak',0) for k,v in (d.get('routines') or {}).items()}))" \
  || echo "{}"
```

**A streak of 3 or more is surfaced on its own line in the digest** — a dead routine must
never hide inside a count.

### 4c-3a — IS THE CARRIED-FORWARD GAP STILL A GAP? (the retirement rule)

A gap is a statement about an artifact that is NOT there. The moment the artifact IS there the
statement is false — and a gap carried forward after its artifact landed is a lie that grows.
Cron #13's `macro-calendar/2026-11-11-midweek.md` was carried across five audits (age 17 h →
41 h → 65 h → 89 h → 113 h) because nothing ever re-checked whether the path had appeared.

So: **before you carry a gap forward, MEASURE it.** The engine has already done that — each
entry of `prior_gaps` in `/workspace/_audit/metrics.json` carries `path_present` (the artifact the
gap names is on `origin/main` right now) and `reconstruction` (that artifact declares itself a
RECONSTRUCTION). Then:

| the prior gap's `path_present` | what you publish |
|---|---|
| `false` | carry it forward — same label, same cause, the age updated (STEP 4c-2), the streak unchanged (STEP 4c-3) — but RE-MEASURE it and REWRITE its detail |
| `true`, and `reconstruction` is `true` | the artifact was REBUILT after the fact: publish it as `reconstructed`, with the cause of the ORIGINAL loss, the path unchanged, and the age measured from the ORIGINAL missed fire (STEP 4c-2). It is NOT a MISSING, and it does NOT change `audit_status` |
| `true`, and `reconstruction` is `false` | the artifact landed after all — a delivery, not a gap. Publish nothing for it and record the routine as delivered |

Which prior gaps are carried at all:

- a prior gap labelled `MISSING` is carried while its artifact is absent (the table above);
- a prior gap labelled `reconstructed` is **NOT** carried again — it was reported once, with the
  cause of the loss; reporting it every audit is noise;
- a prior gap labelled `roster_desync` is **re-derived**, not carried: publish it only if the
  detector still reports that drift (STEP 4e-2);
- a prior gap labelled `stalled`, `present_but_empty`, `partial`, `stale` or `never_delivered` is
  a finding about a SPECIFIC audited date — it is not carried into the next audit.

**The gate checks this.** With `--metrics`, the gate fails the audit if the status file publishes
a `MISSING` gap whose path the engine measured as PRESENT (the gap should have been retired), or
a `reconstructed` gap whose path the engine measured as ABSENT (the claim is not supported). The
measurement and the claim come from the SAME snapshot of `origin/main`, so the check has no race.

### 4c-4 — DID THE FIRE EVER START? (two free signals)

Both of these come from data you already have — the session list and the session's own
messages — and both turn "MISSING" into a diagnosis:

- **THE TITLE.** Every fleet routine titles its session `[<DD-MM>] HH:MM · NN-<name>` as its
  FIRST action. A session titled **`[cron] <file>.md`** is the platform's FALLBACK name: the routine
  never executed its first step. Measured 2026-11-11: 11 of 12 routine sessions carried the
  fleet title and the one that did not was the fire that died with zero tokens.
- **THE TOKEN COUNT.** `usage.total_tokens == 0` on the failing turn means the model call never
  produced output. Read it with
  `mcp_invoke tool_name=session_messages arguments={"session_id":<id>,"limit":2}` — the id
  **UNQUOTED** (see STEP 4c).

A MISSING whose fire never started is `connection_error` (or `platform_500`), and its detail
must say so: "the fire produced no model call (zero tokens) — re-run needed". A MISSING whose
fire ran and built an artifact that never landed is `push_failure` instead. Those are different
fixes, and the difference is free to detect.

## STEP 4d — A RUN THAT CORRECTLY PRODUCED NOTHING (`skipped_by_design`)

A routine can fire, do exactly what it was built to do, and legitimately write no artifact.
Three shapes of that:

- **A window/holiday skip.** The shared `window_check.sh` declined the fire and pushed a
  skip marker: `refs/skipped-markers/<date>_SKIPPED_<stem>.md` on `origin/main`. The marker
  IS the audit trail — its `Reason:` line says why.
- **A fail-closed precondition.** The routine's own key check found a missing credential
  and declined to fabricate output (cron #92a/#92b with `XAI_API_KEY` unset write nothing
  and push nothing — by design).
- **An out-of-window fire.** The schedule fired outside the routine's own window and the
  routine declined.

**A skip is NOT a delivery failure.** The 2026-11-03 audit reported #92a and #92b as
`not_yet_fired` on a day they HAD fired and had correctly written nothing. That is the
mis-classification this step exists to prevent. A routine in this state is NEVER `missing`,
NEVER counted in `missing`, and NEVER published as a `gap:` line.

All three of these must hold before a routine is called `skipped_by_design`:

1. **The routine RAN on `$AUDIT_DATE`.** `cron_read view=runs task_id=<id>` shows a run
   whose `scheduled_at_ms` falls on the audited date. No run ⇒ it is a `never_fired`
   MISSING, not a skip.
2. **The session was HEALTHY.** `session_get session_id=<id>` has an empty
   `status_message`. A quota death carries `2067`; a platform failure carries its own
   message. Those are MISSING, not skips.
3. **The run declined ON PURPOSE.** Either a skip marker exists for that date, or the run's
   own reply says it wrote nothing (read the last assistant message of the session).

Quote the reason from the evidence — the marker's `Reason:` line, or the run's reply.
**Never invent a reason.** A skip you cannot explain is not a skip: leave it MISSING and
say why the evidence was insufficient.

Read the markers like this:

```bash
cd /workspace/.audit
for m in $(git ls-tree -r --name-only origin/main -- refs/skipped-markers/ | grep "$AUDIT_DATE"); do
  echo "--- $m"; git show "origin/main:$m" | grep -m1 '^- Reason:'
done
# attribute the marker to its routine by COMMIT, exactly like the near-miss triage:
git log --format="%h %s" origin/main --grep="$AUDIT_DATE" | grep -E "SKIPPED"
```

A marker whose reason says `out-of-window: US market holiday (2026-11-26)` is a
`skipped_by_design`, not a failure. The holiday list does not turn a skip into a gap.

## STEP 4e — IS EVERY LIVE ROUTINE MONITORED? (the `roster_gap` check)

The roster table in STEP 4 and `tools/schedule-ground-truth.json` are COPIES of what should
be running. A routine that is LIVE on the scheduler but absent from both is **unmonitored**:
this audit never checks its artifact, cron #91's drift guard cannot repair it, and both
report a clean fleet. That is exactly what happened to #26b
(`26b-agentic-pre-market-brief-refresh-0920.md`, task 459637559267655, 09:20 ET): it was
live and firing while the 2026-11-03 audit reported `roster_desync: 0`.

**#26b is in the ground truth now, so the count is 0 — but the CHECK is what matters.**
Run it on EVERY audit. It is the only thing that makes this class of bug impossible to hide
again.

```bash
# 1. the live fleet, saved VERBATIM (never re-typed)
#    mcp_invoke  tool_name=cron_read  arguments={"view":"list","limit":100}
#
#    The payload is ~460 KB (29 tasks with their full prompts) and the tool TRUNCATES it.
#    The FULL payload is persisted on disk under the tool-result artifact directory.
#
#    THE LAYOUT CHANGED on 2026-11-24 and the old tree was NOT deleted, so a path that
#    names only the old shape still "works" -- it just finds a MONTH-OLD snapshot:
#        legacy (pre-2026-11-24):  <session_id>/<tool_call_id>/chunks/*.txt
#        current (2026-11-24+):    <session_id>/<tool_call_id>.txt
#    Recover it from there - do NOT re-run cron_read and do NOT read it into your context.
#    Search BOTH shapes, newest first:
#        CHUNK=""
#        for f in $(ls -t /workspace/.mavis/tool-results/*/*.txt \
#                      /workspace/.mavis/tool-results/*/*/chunks/*.txt 2>/dev/null | head -40); do
#          if grep -q '"tasks"' "$f" 2>/dev/null; then CHUNK="$f"; break; fi
#        done
#        cp "$CHUNK" /workspace/.audit-tasks.json
#    Then confirm it parses AND is LIVE (the scheduler looks forward, so a payload whose
#    newest next_run is in the PAST is a historical record, not the current fleet):
#        python3 -c "import json,datetime;d=json.load(open('/workspace/.audit-tasks.json'));\
#                    ts=d['response']['tasks'];\
#                    print('tasks:',len(ts),'newest next_run:',\
#                    datetime.datetime.fromtimestamp(max(int(t.get('next_run') or 0) for t in ts)/1000),\
#                    'LIVE' if max(int(t.get('next_run') or 0) for t in ts) > \
#                    datetime.datetime.now(datetime.timezone.utc).timestamp()*1000 else 'STALE')"
#    Then confirm it parses:
#        python3 -c "import json;d=json.load(open('/workspace/.audit-tasks.json'));\
#                    print('tasks:',len(d['response']['tasks']))"
#    Measured 2026-11-12: the payload was 462,805 bytes; the truncated view showed a few KB
#    and the whole thing was on disk. Re-running cron_read to "see the rest" costs 3 s and
#    ~120k tokens of context for nothing.

# 2. the detector (fetched at RUN time above) against the ground truth.
#    The extra two fetches (gen_roster.py, deploy_prompts.py) are the OTHER TWO
#    copies of the roster - without them the copy-drift check has nothing to
#    compare against and reports them as "not checked", which is NOT a finding.
python3 /workspace/auditor_roster_check.py --tasks /workspace/.audit-tasks.json \
        --ground-truth "$S" --json
```

Every entry it prints under `roster_gap` becomes a finding, published as:

    roster_gap: <name> (task <id>) is live but not in schedule-ground-truth.json

A `roster_gap` IS a finding even when no artifact is missing: this audit is blind to that
routine. Fixing it means adding the routine to `tools/schedule-ground-truth.json` AND to
this auditor's roster table in STEP 4 AND to `tools/deploy_prompts.py` — a routine with no
row in the deploy harness is a routine the harness cannot byte-verify.

**If the detector cannot run** (fetch failed, parse error), say so once (`errors: 1`) and
carry on with the roster table. Never report the fleet as clean because a check failed.

### 4e-2 — DO THE FOUR COPIES OF THE ROSTER AGREE? (the `roster_copy_drift` check)

The routine list is COPIED into four places, and a copy that drifts is a copy that lies:

| # | Copy | What it is for |
|---|---|---|
| 1 | `tools/schedule-ground-truth.json` | the schedules of record |
| 2 | this procedure's STEP 4 table | the auditor's roster |
| 3 | `tools/deploy_prompts.py` | the deploy harness's task map |
| 4 | `tools/gen_roster.py` `ARTIFACTS` | the roster/index GENERATOR — it renders the README index's Output column and `ROSTER.md` |

The detector compares copy 1 against copies 2, 3 and 4 and reports every disagreement under
`roster_copy_drift` — a routine MISSING from a copy, **and a copy whose SCHEDULE disagrees with
the ground truth**. Schedules are compared as slot sets, so a copy that states a two-slot routine
as two rows still matches a ground truth that states it once (`50 9,15 * * 1-5`), while a copy
that DROPS one of the slots is drift — and a dropped slot means that routine is never checked for
it at all. **Every entry it prints becomes a finding** — and it prints it in the gap format this
audit already uses, so publish each line VERBATIM:

    gap: <routine> roster_desync <path> — cause=cron_update_failed age_h=0 — <detail>

`<path>` is the FILE that disagrees — `cloud-prompts/_shared/auditor-procedure.md`,
`tools/deploy_prompts.py` or `tools/gen_roster.py` — one whitespace-free token, exactly as the
detector prints it. The label is lowercase (`roster_desync`, the contract's spelling) and the
cause `cron_update_failed` is already in the contract's `label_causes`, so a copy drift needs no
new vocabulary and no change to the prompt's reply format.

**Do not rewrite the line.** The detector prints the routine, the label, the path, the cause and
the age in the contract's exact form; a hand-edited line — an uppercase label, a multi-word path,
a missing `cause=` — does not parse, and the gate (STEP 6b) rejects the audit.

Measured 2026-11-12: cron #92's two pre-open slots were missing from copy 4 and from nothing
else. The consequence was that the GENERATED README index published their Output column as
"—", claiming two live routines write no artifact, while this table and the ground truth both
knew they write `preopen-feed/`. The index stated something false and nothing caught it. The
fix is to add the routine to the named copy; the check is what keeps them in step.

The detector's exit code is **3** for copy drift and **1** for a roster gap — they are different
findings and the codes are deliberately different, so nothing that reads "1 = a live routine is
unmonitored" changes meaning. **Read the JSON, not the exit code**: `roster_gap` and
`roster_copy_drift` are independent lists and both can be non-empty.

If the detector reports drift, the finding is `errors: 0` only if the drift is itself the
finding being published — a drift line WITH its cause is a finding, like any other.

## STEP 5 — CLASSIFY EVERY GAP

Every routine ends in exactly one STATE. The four states that matter for the operator are
below; the rest are non-findings and are recorded, never published as a gap.

**A routine's STATE:**

| State | Meaning |
|---|---|
| `delivered` | The artifact exists on `origin/main`, was byte-verified, and landed within the routine's allowed latency (STEP 4a). |
| `delivered_late` | The artifact exists on `origin/main` but landed LATER than the routine's allowed latency (STEP 4a). The artifact IS there, so this is NOT `missing` — it is a finding, and it MUST also carry a `stalled` gap line naming the cause. |
| `missing` | The routine was due, produced nothing, and the failure reason is KNOWN. Counted in `missing`. Never used for a routine that skipped by design. |
| `not_yet_fired` | The routine's current schedule has not reached its first fire date yet (see the SCHEDULE CHANGES block). Expected, not a failure. NOT a gap — record it in the top-level `not_yet_fired` array, never in `gaps`. |
| `skipped_by_design` | The routine RAN and correctly wrote NO artifact (STEP 4d): a holiday window skip, a fail-closed key check, an out-of-window decline. Requires a reason. NOT counted in `missing`, NOT published as a `gap:` line — it gets its own `skipped:` line. |
| `written_off` | The operator accepted this gap (see `WRITTEN_OFF`). NOT a finding — record it in the top-level `written_off` array, never in `gaps`. |
| `not_due` | The schedule does not fire on `$AUDIT_DOW`. Not a gap. |

**A GAP's LABEL** — for a routine that is genuinely missing something, OR that delivered
LATE (STEP 4a). Every gap carries a label AND a cause (STEP 4c-1) AND an age in hours
(STEP 4c-2):

| Label | Meaning |
|---|---|
| `MISSING` | Due, expected, and the artifact is not on `origin/main`. **This is the important one.** |
| `stalled` | The artifact IS on `origin/main` but landed later than the routine's allowed latency (STEP 4a). The run record's duration measures the DISPATCH, not the work, so the latency is the only measure of when the work actually happened. NOT a MISSING — the artifact is there. |
| `present_but_empty` | The path exists but carries no data (a stub was pushed). **A stub is a FAILING delivery, not a delivery**: the metrics script flags an artifact whose content carries a degraded marker (`fetch_failed`, `PROCEDURE_FETCH_FAILED`, `skill_fetch_failed`, `prompt_blocks_fetch_failed`). Publish it as a `present_but_empty` gap with `cause=push_failure` — the push landed a stub rather than the artifact — and leave the routine's state `delivered` (the file DID land, so the headline `missing` count is unaffected). |
| `stale` | The artifact exists but is from an older date than expected. |
| `never_delivered` | STEP 4b: the routine has produced no artifact **at all**, ever, and its first fire date has already passed. Equivalent to MISSING — report it as MISSING with this detail in the reason. |
| `partial` | The artifact exists for the right date but a second expected file for that routine is absent. |
| `roster_desync` | The roster table's schedule differs from the GROUND TRUTH (STEP 4c-0). The ground truth wins. |
| `reconstructed` | The artifact exists at the expected path but was rebuilt after the fact from archival sources, not produced by that date's scheduled run. The file says so — in its title, in its section 0, or in a source-health table further down (see `prior_gaps[].reconstruction` above for the exact marker vocabulary). NOT a MISSING — but NOT a clean delivery either: report it, name the date and the cause of the original loss, and say which layer (aggregate vs strike-level) the file carries. There is no fixed list of them: the ones on `origin/main` as of 2026-11-22 are `options-flow/2026-10-19.md`, `options-flow/2026-10-26.md`, `macro-calendar/2026-11-11-midweek.md`, `ntrt/2026-10-29.md`, `ntrt/2026-10-30.md`, `ntrt/2026-11-02.md`, `ntrt/2026-11-17.md`, `ntrt/2026-11-20.md`, `us-stocks-in-play/2026-11-17-open.md`, `daily-screens/2026-11-05/focus-rvol-snapshot.md`, `daily-screens/2026-11-05/pre-market-gapper.md`, `daily-screens/2026-11-19/breadth-snapshot.md` and `earnings/2026-11-19-reactions-settled.md`, `earnings/2026-11-20-reactions-settled.md`, `earnings/2026-11-20-reminders.md` (plus their `derived/client-safe/` copies). MEASURE it — do not assume this list is current. |

**WHAT A GAP'S DETAIL MUST CARRY** (the detail is the evidence — never leave it bare).

There are TWO texts, and they are not the same text:

- the **status file's** `detail` field — the FULL account of what happened. This is the
  audit's own record and it is where the evidence lives. It may run long (up to 4,000
  characters).
- the **published** `gap:` line's detail — a VERBATIM EXCERPT of that account, at most
  **480 characters**. The operator reads the digest; the archive holds the story. The
  published detail must appear character-for-character inside the status file's detail
  for the same gap — it is a quotation, never a paraphrase.

**WRITE THE STATUS FILE'S DETAIL FIRST, THEN QUOTE IT.** The published line is a copy of
text you have already written, not a second telling of the same story. Write the full
account into the status file, then copy the sentence or two that carries the evidence into
the `gap:` line. (The prompt allows omitting a detail only when there is nothing to
add — so an empty published detail is a failure exactly when the record holds
something the operator is not being shown.)

Measured 2026-12-18: the audit published six gap lines of ~1,200 characters each (~7 KB of
prose) and the operator had to read 7 KB to learn that six routines needed attention. The
status file keeps the long account; the reply carries the first sentence or two of it.

**A published timestamp must be a MEASURED one.** The evidence quotes times — a session's
`status_message`, the minute a commit landed — and every one of them must be a number you
actually measured. A token like `07:1x` or `2026-12-1x` is a placeholder: it reads as a
measurement and it is not one, and no reader can tell the difference. Take the clock from
`TZ=America/New_York date +%H:%M` at the moment you look, never from memory.

The detail must carry:

- **WHAT HAPPENED**, with the evidence quoted: the session's `status_message`, its
  `finish_reason`, its `usage.total_tokens`, the commit that added the artifact, or the exact
  reason a skip marker carries.
- **WHETHER THE FIRE EVER STARTED** (STEP 4c-4): a fire that produced no model call is a
  re-run candidate, and the detail must say so — "the fire produced no model call (zero
  tokens) — re-run needed". A fire that ran and built an artifact that never landed is a push
  failure instead. Different fixes.
- **HOW MANY TIMES** the same finding has already been reported, when the routine's own history
  shows it (the `audit/status` branch). A finding that has now been reported for three
  consecutive days is a DEAD ROUTINE, and the operator must be able to see that from the line.

**A CARRIED-FORWARD GAP IS RE-MEASURED, NOT COPIED.** The label, the cause, the path and the
streak carry forward; the DETAIL does not — you re-measure the artifact's absence today and you
write that day's account. Measured 2026-12-18: the published status file carried the token
`07:0x` in six gap details, and every later audit that copied those details forward
inherited the same unmeasured token. The gate now rejects it (`D12`). Take the clock from
`TZ=America/New_York date +%H:%M` when you re-measure, and write that number.

**These are NOT findings and are NEVER published as a gap line:** `not_due`,
`weekend_no_us_session`, `possible_holiday`, `not_yet_fired`, `written_off`,
`skipped_by_design`. A holiday or a weekend is not a failure — and a gap line without a
cause is a failed audit, so a non-finding must never become a gap line. Record them in
their own top-level arrays (`not_yet_fired`, `written_off`, `skipped_by_design`) and move
on.

**The `roster_gap` check (STEP 4e) is a finding of its own** — it gets its own line, not a
`gap:` line, because the artifact is not what is missing: the routine is not being watched
at all. Record it in the top-level `roster_gap` array and publish it as a `roster_gap:`
line.

## STEP 6 — WRITE THE STATUS FILE

Write `/workspace/_audit/status.json` (create the dir) — NOT into the outputs repo. This is a
local status file; it must not be pushed to `karizaco/minimax-cloud-outputs`, because the
outputs repo holds artifacts, not audit state.

**Schema v3** — the authoritative shape is `tools/auditor-contract.json` (fetched at RUN time
above). Every field below is required. Every gap carries a `detail`: the FULL account, which
is the audit's record — the published `gap:` line quotes an excerpt of it, at most 480
characters (STEP 5):

```json
{
  "audit_date_et": "2026-11-03",
  "audit_run_et": "2026-11-04T07:00:00-04:00",
  "origin_main_sha": "3a8c868",
  "due": 24,
  "delivered": 22,
  "missing": 1,
  "skipped_by_design_count": 1,
  "stale_routines": 0,
  "never_delivered": [],
  "not_yet_fired": [],
  "written_off": [],
  "skipped_by_design": [
    {"routine": "92a-preopen-catalyst-capture",
     "reason": "XAI_API_KEY unset - nothing written",
     "marker": "refs/skipped-markers/2026-11-03_SKIPPED_preopen_capture_0830.md"}
  ],
  "roster_gap": [
    {"name": "26b-agentic-pre-market-brief-refresh-0920.md", "task_id": "459637559267655"}
  ],
  "gaps": [
    {"routine": "25-ntrt-gap-brief-daily", "path": "ntrt/2026-11-03.md",
     "label": "MISSING", "cause": "platform_500",
     "gap_age_hours": 18.4, "streak": 1,
     "detail": "the 09:00 ET fire died with a platform 500 before writing; rebuilt 2026-11-03 03:21 ET"},
    {"routine": "26b-agentic-pre-market-brief-refresh",
     "path": "daily-briefs/2026-11-03-pre-market-refresh.md",
     "label": "stalled", "cause": "quota_2056",
     "gap_age_hours": 26.1, "streak": 0,
     "detail": "the 09:20 ET fire was rejected on the Token Plan 5-hour window (2056) and resumed in place; the artifact landed 1284 min after its schedule"}
  ],
  "routines": {
    "25-ntrt-gap-brief-daily": {"routine": "25-ntrt-gap-brief-daily",
                                 "state": "missing", "streak": 1,
                                 "delivery_latency_min": null},
    "26b-agentic-pre-market-brief-refresh": {"routine": "26b-agentic-pre-market-brief-refresh",
                                              "state": "delivered_late", "streak": 0,
                                              "delivery_latency_min": 1284.0},
    "92a-preopen-catalyst-capture": {"routine": "92a-preopen-catalyst-capture",
                                      "state": "skipped_by_design", "streak": 0,
                                      "delivery_latency_min": null}
  },
  "audit_status": "ok" | "gaps_found" | "failed_no_repo" | "skipped_no_token"
}
```

**`routines` is the per-routine map**: every routine the audit judged carries its `state` and
its `streak`. It is what makes a dead routine visible tomorrow, because the next run carries
the streak forward from this file (STEP 4c-3).

**`gaps[]` entries carry the cause, the age and the streak** — `cause` from the closed
vocabulary (STEP 4c-1), `gap_age_hours` from STEP 4c-2, `streak` from STEP 4c-3.

`not_yet_fired` lists routines whose first fire date has not arrived yet. They are NOT gaps:
they never appear in `gaps` and never affect `audit_status`.
`written_off` lists gaps the operator accepted — NOT findings; they never affect `audit_status`.
`skipped_by_design` lists the routines that ran and correctly wrote nothing — NOT findings:
they never appear in `gaps`, they are never counted in `missing`, and they never affect
`audit_status`. Each one carries a `reason`, and the path to its skip marker where the routine
wrote one.
`roster_gap` lists the live routines that are not in the ground truth. This IS a finding: it
means the audit is blind to that routine.
`roster_desync` IS a finding: it means the roster table is wrong, so report it even when no
artifact is missing.
`audit_status` is `gaps_found` when any gap has label `MISSING`, `present_but_empty` or
`roster_desync`, or when `roster_gap` is non-empty, and `ok` otherwise. A `reconstructed` gap
does **not** change `audit_status` — the path exists and the date is covered — but it is always
reported in `gaps` and named in the reply, so a rebuilt file is never mistaken for a clean run.
A `MISSING` gap is a genuine, actionable finding — name the routine and the exact path so it can
be reproduced.

## STEP 6b — RUN THE CONTRACT GATE (before you push)

This audit's own output is checked by a gate that lives in the repo. Run it before the push: a
digest that breaks the contract must never be published as if it were clean. The gate is fetched
over the same ladder as the rest of the tool set, but by its own block (STEP 4c-0): only a copy
carrying `CHECKER_VERSION: auditor-contract-2026-12-20.1` is accepted, and a stale gate is refused.

**Write the EXACT text you are going to reply with to `/workspace/digest.txt` FIRST**, then gate
that file — so the gate checks the very bytes that get published.

**And then your reply IS that file, byte for byte.** Not the file wrapped in a sentence,
not the file with a line of explanation on top, not the file with a sign-off underneath.
The gate can only check the file; only you can make the chat reply match it. Measured
2026-12-18: the audited reply opened with a prose sentence that no contract template
allows — a human sentence the machine reader has to skip, and every audit's first line
then differed from the last. The gate now rejects a reply that carries a line outside the
contract's templates (`D14`) or that does not start with the summary (`D15`); your job is
to make the file and the reply the same bytes, so the check applies to what is published.
(`D14`/`D15` enforce a rule the PROMPT already states — `No preamble` and
`It MUST be:` the listed line templates — so this is not a new format, it is the old one
finally being checked.)

**Do NOT read `check_auditor_contract.py` to learn the rules.** Reading its 27 KB of source
cost 21 s and ~40 KB of context on the 2026-11-12 fire and taught nothing the contract file
does not already say. The contract itself (`auditor-contract.json`) carries the states, the
causes, the labels and the reply templates; the gate prints one `FAIL <id> <message>` line per
violation. Run it and fix what it names.

```bash
# A gate that is not the CURRENT build is not a gate: run it only if the copy on disk
# carries this run's marker. A missing or stale gate is SKIPPED (never run from an
# older copy) and reported as errors: 1 - see the policy below.
if [ ! -s /workspace/check_auditor_contract.py ] \
   || ! grep -q 'CHECKER_VERSION: auditor-contract-2026-12-20.1' /workspace/check_auditor_contract.py 2>/dev/null; then
  echo "contract-check: NOT RUN (no current gate available) - publish the audit anyway and report errors: 1"
else
  python3 /workspace/check_auditor_contract.py \
        --status /workspace/_audit/status.json \
        --reply  /workspace/digest.txt \
        --tasks  /workspace/.audit-tasks.json \
        --ground-truth "$S" \
        --contract /workspace/auditor-contract.json \
        --procedure /workspace/auditor-procedure.md \
        --metrics /workspace/_audit/metrics.json
fi
```

It exits 0 when the audit satisfies the contract, and 1 with one `FAIL <id> <message>` line per
violation.

**The gate also checks the REPLY'S SHAPE** (`D11``-`D15`, `C22`): that the published detail is
bounded and is a verbatim excerpt of the status file's account, that no timestamp in the
evidence is a placeholder, and that every line of the reply is one of the contract's line
templates. Those checks are **method** rules, and this procedure is where the method lives —
which is why the `AUDITOR-REPLY-HYGIENE-V1` marker above matters: the gate refuses to enforce a
rule the fetched procedure does not teach. If this file is older than
`requires_procedure_version` in the contract, the gate **skips** the hygiene checks and says so
on stdout rather than failing an audit for a rule the routine was never told. When you copy a
`gap:` line out of this file, keep the published detail SHORT and make it an excerpt of the
status file's detail (STEP 5).

- **If it fails, FIX the status file and the digest and run it again** (at most twice).
- **If it still fails, publish anyway** and report `errors: <the number of failures>` — the audit
  trail is worth more than a clean-looking run. Say which checks failed.
- **If the gate itself could not be fetched or run**, publish anyway and report `errors: 1`. The
  gate is SKIPPED in that case — it is never run from an older copy, because a stale gate checks
  fewer rules and reports a broken digest clean.

The gate checks, among other things: that every gap carries a cause from the vocabulary and an age
in hours; that a `skipped_by_design` routine is never `missing` and never a gap; that the digest's
counts agree with the status file; that every live-but-unrostered routine is named; and that a
routine with a three-fire streak is surfaced on its own line.

**The digest's own push line carries THIS audit's delivery latency**, for the same reason the
audit reports the fleet's: the run record measures the dispatch, not the work. Append
` — delivered <HH:MM> ET, <n> min after the 07:00 fire` to the `push:` line. If this audit was
itself stalled (`stall_min` over 5), say so in the same line — a delayed audit is itself a
finding about the fleet.

## GIT PUSH (OPTIONAL)

Push the status file to a SEPARATE branch so the audit trail is preserved without polluting the
artifact branch. **Never push to `main`** — that is the artifact branch, and this cron has no
artifact to contribute to it.

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
for F in push_artifact.sh verify_delivery.sh; do
  D=/workspace/$F
  for U in \
    "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/$F?ref=main" \
    "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/$F" \
    "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/$F" ; do
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
    if [ -s "$D.tmp" ] && ! head -c 200 "$D.tmp" | grep -q '"message"' \
       && head -1 "$D.tmp" 2>/dev/null | grep -q '^#!'; then
      mv -f "$D.tmp" "$D"; break
    fi
    rm -f "$D.tmp"
  done
  [ -s "$D" ] || echo "$F fetch FAILED - the DELIVERY step cannot verify its own push"
done
# Recompute AUDIT_DATE HERE: this is a separate shell from the one that set it in STEP 3, so a
# variable set there does not survive into this block.
AUDIT_DATE=$(TZ=America/New_York date -d "yesterday" +%Y-%m-%d)
sh /workspace/push_artifact.sh --out _audit --add _audit/status.json --branch audit/status \
   --msg "cron 90 delivery-auditor $AUDIT_DATE"

# --verify-bytes: the auditor asks for the STRONGER check. Presence is not delivery -
# a push that staged a different file still leaves the path on the branch. The blob is
# read through the git blob API (the contents API is CDN-cached) and its sha256 is
# compared with the local file's. The other 21 routines keep the presence-only default.
sh /workspace/verify_delivery.sh --path _audit/status.json --branch audit/status --verify-bytes
```

**If the byte check FAILS** (exit 5), the path is on the branch but the published content is
not what was written. Do not claim delivery: report `push: FAILED (byte mismatch)` and say
which file differs. If the byte check is `unverified` (no local file, no API), say so in the
push line rather than rounding it up to a success.

**The target branch is `audit/status`, not `main`** — the status file lives on its own branch so
the audit trail does not pollute the artifact branch. The shared script takes the branch as a
parameter, which is why one implementation serves both this routine and the 21 that push to
`main`.

**CRITICAL — never use `git add -A` here.** Stage ONLY `_audit/status.json`. A blanket add
stages every other file on the branch as DELETED (measured 2026-10-25: 283 files wiped).
**Never `git push --force`.** The push target is the `audit/status` branch, not `main`.

## DELIVERY VERIFICATION (MANDATORY - do this after the push block)

`push_artifact.sh` reports `push: ok` when the path is **present** on the remote branch — that is
an **existence** check. The stronger check is `verify_delivery.sh`, which compares the SHA-256 of
the remote blob against the local file — and it is **fetched by the block above**, because a
helper that is only *called* is not on disk. Always run it:

```bash
sh /workspace/verify_delivery.sh --path _audit/status.json --branch audit/status
```

A `git push` that exits 0 is **not** proof of delivery — a push piped into `head` returns head's
exit status (always 0) and reports a rejected push as a success. That is why the delivery check
exists, and why the push script must never be run with `git push … | head -3`.
