# Cloud Mavis cron: earnings-reaction-bell (cron #15c) — NEW 2026-12-24

You are running as a Cloud Mavis cron on Mavis. Linux sandbox: no PowerShell, no Windows paths.
Output root: /workspace/ (mkdir -p it if missing).

## WHAT THIS SLOT IS

Cron #15b (12:15 ET) publishes the EU/UK session's SETTLED close and move, plus a US gap
PATH whose last point is a mid-session mark: the US cash session is still open at 12:15 ET,
so the give-back it publishes is a snapshot, not an outcome. The question that slot cannot
answer is whether the gap **held into the bell** (the 16:00 ET close).

**This slot answers it.** At 16:05 ET the bell has printed, so the SAME 5-minute series is
re-read and the give-back becomes the SETTLED OUTCOME: how much of the opening move survived
the session, measured from the 09:30 open to the session's closing print.

**It publishes a NEW artifact and never overwrites the 12:15 board.**
`earnings/<date>-reactions-settled.md` belongs to #15b and stays exactly as #15b published
it; this slot writes and pushes `earnings/<date>-reactions-bell.md`. Two routines pushing
one path is how an artifact gets lost, so the paths are kept apart.

**No US price is published as a close that it is not.** The EU/UK table is the settlement
pass's own settled table - the EU/UK cash session closed at 11:30 ET. The US section is a
PATH measured through the bell: every US number in it is an intraday mark from the 5-minute
series, and the last one is the session's closing print (the 16:00 bar).

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation. Give this one a title that says which day it
belongs to:

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] 16:05 · 15c-earnings-reaction-bell`.
   The time is THIS routine's scheduled fire time in ET (16:05); it is part of the title so the conversation list sorts by the clock, not by routine number.

3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`.
4. If the title cannot be set for any reason, carry on. This step must never block the artifact.

## SCHEDULE
Fires 16:05 ET on weekdays: cron `5 16 * * 1-5`, timezone America/New_York. That is five
minutes after the US bell (16:00 ET), when the session's closing print exists and Yahoo's
5-minute series carries it.

## WINDOW CHECK (RUN FIRST, BEFORE FETCHING THE PIPELINE)

The gate below is the ONE shared implementation for the whole fleet — fetch it and run it.

```bash
cd /workspace
S=/workspace/window_check.sh
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/window_check.sh?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/window_check.sh" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/window_check.sh" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$S.tmp" "$U" 2>/dev/null
  if [ -s "$S.tmp" ] && grep -q 'WINDOW_CHECK_V2' "$S.tmp" 2>/dev/null; then
    mv -f "$S.tmp" "$S"; break
  fi
  rm -f "$S.tmp"
done
if [ ! -s "$S" ]; then echo "window-check: UNAVAILABLE - continue and say so"; fi

SCHEDULED_AT_MS=$(mcp_invoke --tool_name session_get --arguments '{"session_id":"me"}' \
  | python3 -c "import sys,json;b=json.load(sys.stdin);print(b['response']['session']['created_at'])")

sh "$S" --scheduled-at-ms "$SCHEDULED_AT_MS" \
   --out earnings --name earnings_reaction_bell \
   --label "Cron #15c earnings-reaction-bell" \
   --market-hours 1600-1700 --nn 15c
```

If the gate exits non-zero, the fire is OUT OF WINDOW: do not fetch the pipeline, do not write an
artifact. The skip marker the gate writes IS the artifact for that day.

## STEP 2 — FETCH THE PIPELINE

The pipeline is the same file cron #15 runs, in `--mode settle`. Fetch it from the AUTHORITATIVE
channels first (the CDNs cache independently and can serve stale bytes for minutes to hours):

1. the **GitHub connector** (`connector__github__get_file_contents`) — authenticated, never
   CDN-cached;
2. the **contents API** with the sandbox token;
3. the **CDN copies** — last resort only.

**Validate the BODY, never the status code.** The copy must carry the `SCRIPT_VERSION` marker,
the **`REACTION_ARTIFACT_V2` capability marker**, and compile cleanly.

```bash
cd /workspace
mkdir -p scripts
S=scripts/earnings_reaction_scanner.py
valid() { [ -s "$1" ] && grep -q 'SCRIPT_VERSION' "$1" 2>/dev/null \
          && grep -q 'REACTION_ARTIFACT_V2' "$1" 2>/dev/null \
          && python3 -c "import sys;compile(open(sys.argv[1]).read(),'x','exec')" "$1" 2>/dev/null; }

mcode-tools connector call connector__github__get_file_contents \
  --args '{"owner":"karizaco","repo":"minimax-cloud-outputs","path":"scripts/earnings_reaction_scanner.py","ref":"refs/heads/main"}' 2>/dev/null \
  | python3 -c "import sys,json;b=json.load(sys.stdin);sys.stdout.write(''.join((x.get('resource') or {}).get('text','') for x in b if isinstance(x,dict)))" > "$S.tmp" 2>/dev/null
valid "$S.tmp" && mv -f "$S.tmp" "$S"

[ -s "$S" ] || curl -sSL --max-time 30 -H "Accept: application/vnd.github.raw" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  -o "$S.tmp" "https://api.github.com/repos/karizaco/minimax-cloud-outputs/contents/scripts/earnings_reaction_scanner.py?ref=main" 2>/dev/null
valid "$S.tmp" && mv -f "$S.tmp" "$S"

[ -s "$S" ] || curl -sSL --max-time 30 -o "$S.tmp" \
  "https://raw.githubusercontent.com/karizaco/minimax-cloud-outputs/main/scripts/earnings_reaction_scanner.py" 2>/dev/null
valid "$S.tmp" && mv -f "$S.tmp" "$S"
rm -f "$S.tmp"

if [ -s "$S" ]; then grep -m1 'SCRIPT_VERSION' "$S"; else echo "pipeline fetch FAILED"; fi
```

If no channel yields a valid script, report `errors: 1` and stop — never improvise the artifact.

## SHARED INSTRUCTIONS (fetch once — these rules apply to every routine)

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
for F in PROMPT-BLOCKS.md; do
  [ -s "/workspace/$F" ] || curl -sSL --max-time 30 -o "/workspace/$F" "$B/$F"
done
```

Read `/workspace/PROMPT-BLOCKS.md` and follow its `## DELIVERY` section.

## STEP 3 — RUN THE PIPELINE IN SETTLEMENT MODE

```bash
cd /workspace
python3 scripts/earnings_reaction_scanner.py --mode settle
```

It writes `/workspace/earnings/<date>-reactions-settled.md` and prints the settlement
summary (`mode: settle`, `eu_rows`, `scan_matched`, `scan_to_settle_max_pp`,
`degraded_sources`). **Give it a generous timeout** (at least 560s): it cross-checks every
published row against Yahoo.

**COPY that file to the bell path - do not push the settled path from this slot:**

```bash
D=$(TZ=America/New_York date +%F)
cp /workspace/earnings/$D-reactions-settled.md /workspace/earnings/$D-reactions-bell.md
```

The `reactions-settled.md` path belongs to #15b. Leave it alone: this slot pushes only
`reactions-bell.md`.

## STEP 4 — THE BELL PATH

The three helpers live in `cloud-prompts/_shared/` and were WORKSPACE-LOCAL until
2026-12-23, which meant a fresh sandbox silently lost the whole section while the artifact
still passed the checker. **Fetch all three, and check them BEFORE you build anything.**

```bash
cd /workspace
S=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
for F in preopen_feed.py us_gap_path.py render_gap_path.py build_us_refs.py; do
  [ -s "/workspace/$F" ] || curl -sSL --max-time 30 -o "/workspace/$F" "$S/$F"
done
for F in preopen_feed.py us_gap_path.py render_gap_path.py build_us_refs.py; do
  [ -s "/workspace/$F" ] || echo "MISSING HELPER: $F"
done
python3 -c "import sys;[compile(open(f).read(),f,'exec') for f in ('/workspace/us_gap_path.py','/workspace/render_gap_path.py','/workspace/build_us_refs.py')];print('helpers ok')"
```

**If any helper is missing or does not compile: do NOT improvise the section.** Publish the
artifact WITHOUT the `## US gap path` section, add ONE degraded source
(`helpers.gap_path_unavailable - <file>: <why>`), and say so in `### Method & caveats` and
in the reply.

Then build the bell path, in this order:

```bash
D=$(TZ=America/New_York date +%F)
# 1. the MORNING BOARD's pre-market prints and reference closes
python3 /workspace/build_us_refs.py \
  --artifact /workspace/earnings/$D-reactions.md --out /workspace/us_ref_close.json
# 2. the path itself - for a PAST date the helper's cutoff is the 16:00 bell, so
#    the re-read publishes the session's closing print, not an empty "now"
SYM=$(python3 -c "import json;print(','.join(json.load(open('/workspace/us_ref_close.json')).keys()))")
python3 /workspace/us_gap_path.py --date $D --symbols "$SYM" \
  --out /workspace/gap_path_raw.json --refs /workspace/us_ref_close.json
# 3. splice the section into the BELL artifact
python3 /workspace/render_gap_path.py --mode bell \
  --artifact /workspace/earnings/$D-reactions-bell.md \
  --morning /workspace/earnings/$D-reactions.md --raw /workspace/gap_path_raw.json
```

**What the section must say, and what it must not:**

- **The pre-market column is the MORNING BOARD's** (`Pre-mkt % @08:00`), not a live scanner
  print taken at read time (measured 2026-12-22: PEPG read 19.41% live against 17.58% on the
  board). The helpers take the board's number; never substitute a live one.
- **The give-back is measured from the 09:30 OPEN** to the bell, and the second measure is
  the **pre-market-to-open give-back** (`Gone before the bell`) - what the morning board's gap
  lost BEFORE the session started. Both are published; neither is a filter.
- **The fading counts are SCOPED.** A name whose opening move was inside the 2% noise band has
  no gap to give back: its give-back cell is the helper's arithmetic, not a fade. Count
  "fading in progress" among the names that opened with a REAL gap, and publish the all-names
  count beside it with its scope.
- **This is the SETTLED outcome**, not a snapshot - the bell has printed. Say so plainly, and
  do not call it a mid-session read.
- **The give-back is a DESCRIPTOR:** no name is dropped or re-ranked for a high give-back, and
  a name whose give-back is material is marked **fading in progress**.

**No catalyst research happens in this slot.** The artifact reuses the morning's catalyst file
(`/workspace/catalog/catalysts/<date>.md`), which the 08:00 ET run already filled in. Do
**not** run web searches here, and do **not** rewrite the catalog file.

## STEP 4 — VERIFY THE ARTIFACT AGAINST THE CONTRACT (before the push)

The pipeline renders the contract by construction, but fetch the independent checker and run it.
It exits 1 and names every violation.

```bash
C=/workspace/check_reaction_artifact.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/check_reaction_artifact.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/check_reaction_artifact.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/check_reaction_artifact.py" ; do
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$C.tmp" "$U" 2>/dev/null
  else
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$C.tmp" "$U" 2>/dev/null
  fi
  if [ -s "$C.tmp" ] && ! head -c 200 "$C.tmp" | grep -q '"message"' \
     && grep -q 'CHECKER_VERSION: reaction-checker-2026-11-20.1' "$C.tmp" 2>/dev/null; then
    mv -f "$C.tmp" "$C"; break
  fi
  rm -f "$C.tmp"
done
if [ ! -s "$C" ] || ! grep -q 'CHECKER_VERSION: reaction-checker-2026-11-20.1' "$C" 2>/dev/null; then
  echo "check_reaction_artifact.py: UNAVAILABLE (no copy carrying CHECKER_VERSION: reaction-checker-2026-11-20.1) - do NOT publish an artifact that was not gated"
  exit 1
fi
python3 "$C" /workspace/earnings/${DATE}-reactions-bell.md || { echo "CONTRACT CHECK FAILED - fix the artifact before pushing; publish NOTHING"; exit 1; }
```

**If the checker cannot be fetched, the run FAILS CLOSED — publish nothing.** The ladder demands
`CHECKER_VERSION: reaction-checker-2026-11-20.1`, so a copy left over from an earlier day is
REFUSED rather than run: an older checker checks fewer rules and would report an artifact clean
that it never really checked (the cron #92 failure of 2026-11-20). If the gate cannot be set up,
say so in `### Method & caveats` and push NOTHING. If it RUNS and fails, fix the artifact and run
it again. **Do not push an artifact the checker rejected.**

## GIT PUSH

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
for U in "$B/push_artifact.sh" "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/push_artifact.sh"; do
  [ -s /workspace/push_artifact.sh ] || curl -sL -o /workspace/push_artifact.sh "$U"
done
sh /workspace/push_artifact.sh --out earnings --add earnings/{date}-reactions-bell.md --branch main --nn 15c
sh /workspace/verify_delivery.sh --path earnings/{date}-reactions-bell.md --branch main
```

**If the push script cannot be fetched**, use the inline fallback in
`cloud-prompts/_shared/push_artifact.sh` — but never `git add -A`, and never
`git push … | head -3` (that returns head's exit status and reports a rejected push as success).

## DELIVERY

The reply format is the house standard in `cloud-prompts/_shared/PROMPT-BLOCKS.md` — follow its
`## DELIVERY` section (prose opener, `### Signal`, `### Method & caveats`, `### Files`,
`### Push / errors`).

**What this reply must carry:** the settled EU/UK table's biggest movers, the
`scan_to_settle` measurement (how many rows matched the morning scan, the median and maximum
drift, how many moved more than 1pp) — that number is the point of this slot — and the delivery
latency. The reply's `errors:` count MUST equal the artifact's `degraded_sources:` count.

Do not narrate tool calls. Tool call → result → write → push → reply.

**What this reply must carry:** the bell outcome - how many of the measured names held into the
bell, the biggest give-backs, the names that reversed outright - the count of names measured
and the count that faded (with the scope stated), and the delivery latency. The reply's
`errors:` count MUST equal the artifact's `degraded_sources:` count.

## CRITICAL REMINDERS
1. Window check first. If it says out-of-window, exit cleanly — the SKIPPED file is the artifact.
2. **Never overwrite #15b's board.** This slot pushes `earnings/<date>-reactions-bell.md`
   only; `earnings/<date>-reactions-settled.md` belongs to #15b.
3. **The bell read is the SETTLED outcome.** The 12:15 ET board stays a mid-session snapshot.
4. **No catalyst research in this slot** — the morning's catalog file already carries the
   catalysts. Do not run web searches here.
5. Read-only. No trade ideas. Never fabricate a value.
6. The give-back is a DESCRIPTOR: no name is dropped or re-ranked for it.
7. If the cross-check reports any mismatch, say so in the chat reply.
