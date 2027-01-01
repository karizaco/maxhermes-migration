# Shared prompt blocks — the fleet-wide instructions

Fetched at run time by every digest routine in `cloud-prompts/cron-prompts/`. These are the
instructions that are **identical across the fleet**, so they are written once here instead of
being copied into 20 prompts. Each prompt keeps only what is specific to its own routine
(schedule, window check, skill URL, output path, push target) and points here for the rest.

**This file is authoritative for the sections it contains.** If a routine's own prompt and this
file disagree on a rule here, this file wins — with ONE carve-out: `## DELIVERY` below is the
house STANDARD reply format, not an override. The routines listed in
`cloud-prompts/cron-prompts/README.md` as machine-read exceptions (#07, #90, #01, #92a, #92b)
keep their OWN reply format, and their own prompt wins for them. Do not "normalise" an
exception to the standard form — that is a regression, not a fix.

USAGE — fetch it in the same first step as the skill spec:

    B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
    D=/workspace/PROMPT-BLOCKS.md
    for U in \
      "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/PROMPT-BLOCKS.md?ref=main" \
      "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/PROMPT-BLOCKS.md" \
      "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/PROMPT-BLOCKS.md" ; do
      curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
        -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
      if [ -s "$D.tmp" ] && ! head -c 200 "$D.tmp" | grep -q '"message"'; then
        mv -f "$D.tmp" "$D"; break
      fi
      rm -f "$D.tmp"
    done
    [ -s "$D" ] || echo "PROMPT-BLOCKS.md fetch FAILED - write a stub artifact with `_source=prompt_blocks_fetch_failed`"

If the fetch fails, write a stub artifact with `_source=prompt_blocks_fetch_failed` and reply with
the failure. Do NOT improvise these rules from memory — the fallback chain, the source ladder and
the response format are what keep a degraded run honest.

---

## WHERE A FINDING GOES (never agent memory)

A routine's findings are **artifacts and repo documents**. Agent memory is the wrong home for
them, and writing them there is the single biggest cause of the hot layer outgrowing its budget.

| What you found | Where it goes |
|---|---|
| A data quirk, a trap, a corrected procedure | `docs/IMPROVEMENTS-cronNN-<routine>.md` in `karizaco/maxhermes-migration` (the convention is in `docs/README.md`) |
| A change to how THIS routine works | its own skill spec `cloud-prompts/skills/<name>/SKILL.md` — the next fire fetches it, so **no `cron_update` and no byte-drift risk** |
| A fleet-wide rule | this file, or `cloud-prompts/_shared/RUNTIME-CONTRACT.md` |
| A defect in a prompt or a shared script | the repo file itself, plus a line in the matching `docs/IMPROVEMENTS-*.md` |

**Do NOT write findings into agent memory.** The hot layer is a short list of rules that apply to
*every* future session. A routine-scoped finding does not belong there: it buries the
cross-session rules, and it goes stale the moment the routine changes.

**Do NOT append a dated section.** Notes that arrive as `### Untitled (YYYY-MM-DD)` headings are
the main reason the hot layer keeps growing — each one is a new heading that nothing ever merges
or retires. If a rule genuinely is cross-session, fold it into the existing section it belongs to.

**The repo is the durable record.** It is version-controlled, reviewable, and it is where the next
session will look. Agent memory is not a backup for the repo — it is the short index of what the
repo cannot tell you.

---


---

## WINDOWS-SAFE FILENAMES (never write `:` into a path)

Artifact paths must be valid on **Windows NTFS** as well as Linux. A basename containing
`:` (or `<>"|?*`) cannot be checked out on Windows — this already broke 76 files in
`minimax-cloud-outputs`.

**Rules**
1. **Never put a clock time in a filename.** Write `reversal-bullish-3_55.md`, not
   `reversal-bullish-3:55.md`. Put the wall-clock time in the **body** or the title
   (`15:55 ET`), not in the path.
2. Prefer letters, digits, `.`, `-`, `_`. If you invent a companion file
   (`…-near-misses.csv`, `…-CORRECTION.md`), keep the **same safe stem**.
3. `push_artifact.sh` rewrites illegal basenames before staging. That is a safety net,
   not permission to generate bad names. Generators and prompts must already emit the
   safe form.
4. Historical `…3:55…` files in the outputs repo stay until a separate cleanup. Readers
   and auditors accept `3[:_]55` during the transition.

## SHARED HELPER FETCHES (run these in step 1, with the skill spec)

The shared helpers are downloaded from the repo at run time. **Fetch them with the ladder below** —
the **contents API first**, because the CDNs cache `main` independently and one of them WILL be
stale: measured 2026-11-04, `raw.githubusercontent.com` served a stale blob for >17 minutes after a
push while the contents API was fresh.

The old `[ -s file ] || curl` loop was **dead**: the first successful download satisfied the guard,
so the fallback URL was never reached and a file already on disk was never refreshed.

```bash
for F in push_artifact.sh verify_delivery.sh skip_marker.sh check_reply.py; do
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
```

**Do this in step 1.** A helper that is only *called* is not on disk: `verify_delivery.sh` and
`skip_marker.sh` are invoked by the routines, and nothing else downloads them. If you skip this
block, the DELIVERY step either finds no script or falls back to the prompt's own fetch, which
takes the first URL only — the raw CDN, which may be stale.

**A routine-specific engine is NOT in that list.** Cron #16 runs `_shared/relvol_screen.py`, which
is fetched by that routine's own prompt and skill spec with a capability-marker check
(`RELVOL_SCREEN_V1`) — because fetching it fleet-wide would download a file most routines never
call. The rule is the same, though: **a helper that is only *called* is not on disk**, so fetch
it or the run silently degrades.

## RUN STATUS, EARLY CLOSES AND LATENESS (window_check.sh V3)

`window_check.sh` prints more than a pass/fail since 2026-12-27. **The lines below are
instructions, not decoration** — follow every `note:` it prints.

| Line it prints | What you must do |
|---|---|
| `session-close: 16:00 ET` | nothing — a normal session |
| `session-close: 13:00 ET (EARLY CLOSE on <date>)` | every "close", "16:00 bell", "settled close" and "pre-close read" in this run means **13:00 ET**. Write `session_close_et: "13:00"` and `early_close: true` into the artifact's front matter. Never print "16:00" for that session. |
| `session-mode: settled-close` | the slot fires after the early close: the session is **over**. Read the 13:00 close as the final print; never call this read "intraday". |
| `run-status: late` + `lag_min: N` | write `run_status: late` and `lag_min: N` into the front matter and name the lag in the scan line's caveat (`published N min late`). The board is a **reconstruction of the slot**, not a live read — say so in the opener. |
| `run-status: on_time` | write `run_status: on_time` (or omit it). |
| `out-of-window: early close - ...` | the policy (`_shared/slot-policy.json`) declined a pre-close slot on an early-close day. Reply with the out-of-window lines; the marker is the audit trail. |

The early-close calendar is `_shared/nyse-early-closes.txt`; what each slot does on one is
`_shared/slot-policy.json`. Both are fetched at run time — never keep a copy in a prompt.

`push_artifact.sh` (PUSH_ARTIFACT_VERSION 2026-12-27.1) turns the window check's state and the
artifact's own scan line into a **run record** at `runs/<YYYY-MM>/<date>__<NN>__<slot>.json`
in the outputs repo, in the same commit as the artifact. You do not write it — but it reads
your scan line and front matter, so they must be right (see the STATUS CONTRACT below).

## STATUS CONTRACT (one status, said the same way in every place)

A run's status is said in three places — the scan line, the front matter and the chat reply —
and on 2026-12-23 they disagreed in most of the fleet (`**DEGRADED 1 · ...**` over
`Status: ok`; `status: ok` beside `degraded_sources: 2`). A reader cannot tell which to trust,
and the outputs repo's views count the wrong one. So:

1. **One vocabulary.** The front matter's `status:` is exactly one of `ok`, `degraded`,
   `skipped`, `failed` — the same word as the scan line's state, lower-cased.
2. **The counts agree.** `**DEGRADED n · ...**` ⇔ `status: degraded` and
   `degraded_sources: n`. `**OK · ...**` ⇔ `status: ok` and `degraded_sources: 0` (or absent).
   `status: ok` with `degraded_sources` above 0 is **forbidden** — that run was degraded.
3. **Lateness is a separate axis.** A late run that is otherwise clean is `status: ok` with
   `run_status: late`. Do not fold lateness into `status`, and do not invent a `LATE` scan
   state — the platform stall is already counted in `errors:` (see `## DELIVERY` item 5).
4. **A body `- Status:` line, if the skill has one, repeats the front matter word.** Never
   a different word.
5. `push_artifact.sh` records both claims and sets `status_consistent: false` in the run
   record when they disagree; the outputs repo's views show that as a defect of the run.
6. **The routine's own gate wins.** A checker that pins the front matter is the contract for
   that routine: #26b's `check_premarket_refresh.py` requires `status: ok` and reports a
   degraded pull through `pull_late` and its `## 5. Source health` section. Do not change a
   pinned value to satisfy this section - a gate failure blocks the publication.

## SOURCE STATUS (read it before the first data call)

`_shared/source-status.json` is the fleet's machine-readable account of which sources work
**from the Cloud egress**, with the evidence for each. Fetch it in step 1 (a JSON file, so the
shell-script `#!` check above does not apply):

```bash
D=/workspace/source-status.json
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/source-status.json?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/source-status.json" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
  if [ -s "$D.tmp" ] && grep -q '"schema": "source-status/1"' "$D.tmp"; then mv -f "$D.tmp" "$D"; break; fi
  rm -f "$D.tmp"
done
[ -s "$D" ] || echo "source-status: unavailable"
```

then:

- **`use: skip`** (`retired`, `gated`) — do **not** call the source and do not probe it. Run the
  entry's `fallback` as your primary path. A `retired` source is the routine's normal path,
  **not** a degradation: it does not count in `degraded_sources` or `errors:`, and the
  scan line does not say DEGRADED because of it. Name it once, in `### Method & caveats`:
  `ntrt-backend: retired (source-status 2026-12-27) - Mode B is the primary`.
- **`status: down`** — try it **once**, fall through on failure, and count it.
- **`status: degraded`** — try it, fall through, and count it only if it actually failed.
- **`client`** — when an entry names a client requirement (e.g. Nasdaq: urllib with a plain
  `Mozilla/5.0` User-Agent), use exactly that. A Chrome-like UA against `api.nasdaq.com` is
  a self-inflicted outage, not a finding.
- **Do not edit the file from a routine.** When a run measures a change (a `down` source
  answers, an `ok` one fails), say so in the reply's `### Method & caveats` with the evidence;
  cron #01 and the operator update the file.

If the fetch fails, proceed exactly as before this section existed (probe and fall through)
and say `source-status: unavailable` in `### Method & caveats`.

## ARTIFACT LAYOUT (a reader gets the point in thirty seconds)

The narrative artifacts had grown until one trading day (2026-12-23) published ~151,000 words
of markdown — about ten hours of reading — while the signal shrank. Every narrative `.md`
artifact keeps its skill's sections, but **opens** like this:

1. Front matter, H1, the scan line (`## DELIVERY` item 0) — unchanged.
2. **`## At a glance`** — at most **five** one-line bullets, in this order:
   - **what changed since this routine's previous artifact**: names that are *new*, names
     that *dropped off*, names *still on* (counts plus the top names) — the day-over-day diff
     is the unit a reader actually uses;
   - the **one number** that carries the story;
   - the **one deviation** that most changes how the artifact should be read (a fallback, a
     late run, an early close) — deviations stay at the top, never only in a caveats section;
   - where the long detail is (`full table: <file>.csv`).
3. Then the skill's own sections.

**A pinned skeleton wins.** When the routine's gate pins its headings or front-matter keys
(today: #04's `check_bonde_artifact.py` requires an exact heading list; #26b's
`check_premarket_refresh.py` rejects unpinned front-matter keys - the four V3 labels
`run_status`, `lag_min`, `session_close_et` and `early_close` are pinned there as optional),
do NOT add a heading or an unpinned key.
Put the at-a-glance bullets as plain lines directly under the scan line, before the first
heading, and carry `run_status`/`lag_min`/`early_close` in that block as text. When the skill
already opens with a summary section (`## TL;DR`, `## Bottom line`), keep it and put the
diff bullet first inside it, unless its gate fixes that section's line count.

**Tables in the `.md` have at most eight columns.** The full-width table belongs in the
companion `.csv`; the `.md` shows the columns a reader compares. **An empty table is one
sentence** ("No name met the gate - 0 of 412 screened"), not a 25-column header over no rows.

**Say a sentence once.** Do not repeat the same caveat in the front matter, a blockquote and
the body (cross-asset repeated a 120-word sentence three times). Put long method notes in a
closing `## Method & caveats` section or inside `<details><summary>Method</summary> ...
</details>` — GitHub renders that collapsed, and the client-safe renderer flattens it.

---

## FETCHING A GATE (a checker) — THE MARKER IS THE GATE

Every routine that publishes an artifact verifies it with a CHECKER. The checker is a run-time
dependency, so it is fetched at run time — and **a fetch that does not demand a capability
marker can hand back an OLDER checker that checks fewer rules and still exits 0 on an artifact it
never really checked.** The CDNs cache `main` independently (measured 2026-11-04:
`raw.githubusercontent` served a stale blob for >17 minutes after a push while the contents API was
fresh). Cron #92 hit exactly this: a three-day-old gate reported a correct board as broken and
would have demanded a build with no EDGAR leg at all.

**Four rules. They are not decoration.**

1. **All three mirrors, the contents API first.** It is authoritative and is not CDN-cached.
2. **The acceptance test must demand the marker** — a string that literally occurs in
   `tools/<checker>.py`. Grepping for the FILENAME is not a marker check: every copy contains its
   own name, so a stale build walks straight in.
3. **Fail closed.** If no copy carries the marker, publish nothing. An ungated artifact is not a
   deliverable.
4. **Never run a gate from a local relative path** (`python3 tools/check_x.py` — the cron
   sandbox's cwd is not a repo checkout) and never straight from a URL
   (`python3 https://…`).

```bash
C=/workspace/tools/CHECKER_NAME.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/CHECKER_NAME.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/CHECKER_NAME.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/CHECKER_NAME.py" ; do
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$C.tmp" "$U" 2>/dev/null
  else
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$C.tmp" "$U" 2>/dev/null
  fi
  if [ -s "$C.tmp" ] && ! head -c 200 "$C.tmp" | grep -q '"message"' \
     && grep -q 'MARKER_STRING' "$C.tmp" 2>/dev/null; then
    mv -f "$C.tmp" "$C"; break
  fi
  rm -f "$C.tmp"
done
if [ ! -s "$C" ] || ! grep -q 'MARKER_STRING' "$C" 2>/dev/null; then
  echo "CHECKER_NAME.py: UNAVAILABLE (no copy carrying MARKER_STRING)"
  echo "no artifact; no push"
  exit 1
fi
python3 "$C" --md "$MD_PATH" --csv "$CSV_PATH"   # the same arguments the checker took before
```

**The marker must identify the CHECKER, not the artifact.** An artifact-contract marker (e.g.
`REACTION_ARTIFACT_V2`) does not tell two checker builds apart — the checker can gain rules while
the artifact format stays the same, which is exactly how a stale gate passes a ladder.

**The fleet gate for this rule is `tools/audit_checker_ladders.py`** (it fails on a missing
ladder, a missing marker, a filename-grep, a gate that does not fail closed, a gate run from a
local path or from a URL, and a checker no procedure fetches). Its fault-injection suite is
`tools/test_checker_ladder.py`. If you add a gate, add it to that audit's world: a checker that
no procedure fetches runs from nowhere, and that is how cron #07 published an unguarded artifact
for a week.

---

## CONVERSATION TITLE (do this FIRST, before anything else)

Every scheduled run gets its own conversation — one conversation per fire, never appended to an
earlier run's conversation. Give this conversation a title that says which day this run belongs
to, so the conversation list stays scannable.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] <HH:MM> · <NN>-<routine name>`. Take `<NN>` and `<routine name>` from the
   first line of this prompt (`# Cloud Mavis cron: <routine name> (cron #NN)`), and take the time
   from THIS routine's own `## SCHEDULE` block — the fire time in ET, which the prompt states
   literally. It is part of the title so the conversation list sorts by the clock, not by
   routine number.
   Example: `[31-10] 10:00 · 12-cross-asset-correlation-snapshot`.
3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

## MCP TOOLS AVAILABLE

The **MCP-over-HTTP bridge** (`_shared/mcp_bridge.py` — see PRIMARY SOURCE) is the market-data
source. Then `web_search`, `web_fetch`, `bash` (curl, python3), `connector__github__*` (repo
writes). **No `mcp__*` finance tool is registered on this runtime** — do not call one and do not
invent tool names.

**Two finance MCPs are not registered but ARE installable, and they work.** They are local stdio
servers, not platform tools:

| Server | Tools | What it adds |
|---|---|---|
| `tradingview-mcp` | 73 | `egx_stock_screener`, `egx_market_overview`, `rating_filter`, `bollinger_scan`, `multi_timeframe_analysis`, `volume_breakout_scanner` |
| `financekit-mcp` | 17 | `stock_quote`, `multi_quote`, `correlation_matrix`, `options_chain`, `earnings_calendar`, `sector_rotation`, `market_overview` |

```bash
DIR=/workspace/tvmcp; mkdir -p "$DIR"
for P in tradingview-mcp financekit-mcp; do
  env -u PIP_INDEX_URL -u UV_INDEX_URL \
    UV_DEFAULT_INDEX="https://pypi.org/simple" UV_INDEX_URL="https://pypi.org/simple" \
    uv pip install --python python3.11 --target "$DIR" "mcp<2" "$P"
done
PYTHONPATH="$DIR" "$DIR/bin/tradingview-mcp"     # stdio server; console script is `financekit`
```

**The `mcp<2` pin is MANDATORY** — the packages bundle mcp 2.x, where `FastMCP` was renamed
`MCPServer`; without the pin the server dies with `No module named 'mcp.server.fastmcp'`. Note
that `egx_stock_screener` filters on an **opaque vendor `min_score`** — use it for discovery,
never as an artifact's published criteria, because a score you cannot explain is a criterion you
cannot defend. Full recipe, argument shapes and per-routine fit: topic `mcp-bridge-data-quirks`
and `cloud-prompts/_shared/RUNTIME-CONTRACT.md` section 2d.

## RUNTIME DATA-SOURCE CONTRACT (read before fetching any data)

**The `mcp__*` tools named above DO NOT EXIST in this runtime.** Do not attempt an MCP call and do
not wait for one to appear — a tool-not-found error converts into an early abort with no artifact.
Use instead: `web_search`, `web_fetch`, `bash` (curl, python3), and `connector__github__*` for repo
writes.

**Source ladder — try in this order, fall through on a real failure:**

1. bridge `market-recap` → `get_quotes` (batch quotes, `previous_close`, `change_pct`, `volume`,
   `as_of`, `market_state`). Not rate-limited. **This is the quote source of record.**
2. TradingView scanner `POST https://scanner.tradingview.com/america/scan` — movers, RVol,
   `premarket_volume`, `halted`, `market_cap_basic`. **Build the body with the VALIDATED CLIENT
   `_shared/tv_scan.py`** (fetch ladder in RUNTIME-CONTRACT §2a-bis): the scanner has three
   `sort` shapes and only `{"sortBy": ..., "sortOrder": ...}` works — an ARRAY sort 400s and
   `{"column","order"}` returns 200 with UNSORTED rows. `tv_scan.py validate` refuses a bad
   body before it is sent, `scan` checks the pull for truncation, `diagnose` names the cause of
   a failure.
3. Yahoo JSON — **availability varies by egress** (429 from one cron session, 200 from another on
   the same day). Try it; on 429/401 fall through. `quoteSummary`/`options` need the crumb.
4. Nasdaq API, SEC EDGAR (needs a contact-style User-Agent), CoinGecko, Frankfurter, Treasury CSV.
   **The Nasdaq rung IS REACHABLE from this egress — over `urllib` with a plain
   `Mozilla/5.0` User-Agent** (measured 2026-12-24: `/api/quote/{SYM}/info` HTTP 200 in
   0.1-0.6 s, 38/38 sampled symbols, and 4,802/4,857 settled prints over the full universe;
   `/marketmovers`, `/dividends` and `/calendar/earnings` all HTTP 200).
   **The earlier "UNREACHABLE since 2026-12-18" note was a CLIENT defect, not an origin
   block**: `curl` exits 92 under HTTP/2 and 28 under HTTP/1.1, and the
   `Chrome/120.0.0.0` User-Agent is SILENTLY blocked even over `urllib` (every request
   hangs to its timeout, 0 bytes). **So a Nasdaq pull MUST use `urllib` + a plain
   `Mozilla/5.0` UA, and a Nasdaq pull that returns nothing must be re-probed that way
   before it is published as an outage** — an outage claim proved with the wrong client is
   a false statement about the source, not a degraded run.
   A routine that still cannot reach it (the bulk earnings calendar, the consolidated close,
   the official 4:00 PM print, the dividend API) may fall through to the TradingView scanner
   (`earnings_release_next_date` / `earnings_release_date`), the Yahoo chart API, or the
   issuer's own IR page — and must publish the outage as ONE degraded source that names the
   symptom. **A budget allocated by an evidence gap must not be starved by an outage.**

**A 429/403 is a RATE LIMIT, not a missing symbol.** Never report "no data" for a symbol you never
successfully queried. Retry once after a short sleep, then fall through.

**Sanity-check the RESPONSE BODY, not just the HTTP status.** Stooq returns 200 with a JavaScript
challenge, not CSV.

Full endpoint list + measured status:
`https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/RUNTIME-CONTRACT.md`

### MCP AVAILABILITY PROBE (non-blocking, one cheap call)

```bash
B=https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared
D=/workspace/probe_mcp.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/probe_mcp.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/probe_mcp.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/probe_mcp.py" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
  if [ -s "$D.tmp" ] && ! head -c 200 "$D.tmp" | grep -q '"message"' \
     && head -1 "$D.tmp" 2>/dev/null | grep -q '^#!'; then
    mv -f "$D.tmp" "$D"; break
  fi
  rm -f "$D.tmp"
done
[ -s "$D" ] || echo "probe_mcp.py fetch FAILED - record `probe_unavailable` in `## Source health` - it is NOT a finding"
python3 /workspace/probe_mcp.py
```

Record the result in this run's `## Source health`. It prints exactly one of:
- `catalog_ok total=N finance_tools=0` — catalog healthy, no financial MCP registered.
- `catalog_ok total=N finance_tools=K` — **a financial MCP has LANDED. Switch to it this run.**
- `catalog_unreachable` — the probe failed. **NOT** evidence that no MCPs exist.
- `probe_unavailable` — the probe binary is absent. **NOT a finding**; use the source ladder.

### PRIMARY SOURCE: the MCP-over-HTTP bridge (use this FIRST)

The `mcp__*` tool names above are NOT registered here, but the MCP SERVERS are reachable
over plain HTTPS JSON-RPC from the sandbox. A ready-made bridge is published with the set:

  https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/mcp_bridge.py

```bash
D=/workspace/mcp_bridge.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/mcp_bridge.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/mcp_bridge.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/mcp_bridge.py" ; do
  curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
    -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
  if [ -s "$D.tmp" ] && ! head -c 200 "$D.tmp" | grep -q '"message"' \
     && head -1 "$D.tmp" 2>/dev/null | grep -q '^#!'; then
    mv -f "$D.tmp" "$D"; break
  fi
  rm -f "$D.tmp"
done
[ -s "$D" ] || echo "mcp_bridge.py fetch FAILED - fall back to web_search, then the curl ladder"
mkdir -p /workspace/_mcp && cd /workspace/_mcp
printf '%s' '{"symbol":"SPY","period":"1m"}' > a.json
python3 /workspace/mcp_bridge.py stocktwits chart_data a.json      # OHLCV, sentiment, trending
printf '%s' "SELECT ticker, strftime(date, '%Y-%m-%d') AS d, close, volume FROM shibui.stock_quotes WHERE ticker = 'SPY' ORDER BY date DESC LIMIT 3" > q.txt
printf '%s' "SELECT ticker, close FROM shibui.stock_quotes WHERE ticker = 'SPY' ORDER BY date DESC LIMIT 3" > q.txt
python3 -c "import json,sys;print(json.dumps({'query':open('q.txt').read(),'user_prompt':'latest SPY close'}))" > b.json
python3 /workspace/mcp_bridge.py shibui stock_data_query b.json   # history to 1962, fundamentals, screeners, EDGAR

# --- market-recap: the primary quote + movers source (verified 2026-10-31) ---
printf '%s' '{"symbols":"SPY,QQQ,IWM,DIA,XLK,XLF,SMH,XBI"}' > c.json
python3 /workspace/mcp_bridge.py market-recap get_quotes c.json  # price, previous_close, change_pct, volume, day_high/low, as_of, market_state
printf '%s' '{}' > d.json
python3 /workspace/mcp_bridge.py market-recap top_movers d.json  # ranked gainers/losers/most-active
python3 /workspace/mcp_bridge.py market-recap market_snapshot d.json # indices, yields, FX, futures
python3 /workspace/mcp_bridge.py --list-packs                   # SEMANTIC DISCOVERY, not an inventory

# --- Barchart (AWS-WAF blocked for plain curl; works via headless chromium) ---
curl -s -o /workspace/barchart_fetch.py \
  https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/barchart_fetch.py
python3 /workspace/barchart_fetch.py --symbols SPY,QQQ,AAPL    # batch quotes
python3 /workspace/barchart_fetch.py --list top-gainers --limit 20
```

**Verified 2026-10-28:** both servers answer, 6/6 identical values over 6 calls (median 204 ms),
returning the same close web_search gave (SPY 769.66, 2026-10-27) while Yahoo JSON was 429.
Fetch the bridge with the 3-URL ladder above - a freshly pushed file can 404 on the raw CDN
for a few minutes. The bridge returns `{"error": ...}` and a non-zero exit on failure, so a
failed call can never be mistaken for data. **Pass tool args as a FILE, not inline** - shell
quoting corrupts the JSON. Server/tool reference: the RUNTIME-CONTRACT.md URL above.

**Order of attack: MCP bridge -> `web_search` -> curl ladder.** The bridge is the richest
source, so try it before Yahoo. If it fails, fall through.

**THE BRIDGE IS METERED — the data is not rate-limited, the gateway is.** The Pipeworx
allowance is **50 tool calls/day per egress IP, shared across the whole fleet** (200/day with a
free key: `X-API-Key` / `?apikey=`; store it as `PIPEWORX_API_KEY` and `_shared/mcp_bridge.py`
sends it automatically). Every call costs one unit **regardless of how many symbols it returns** —
so **batch size, not symbol count, is what matters**.

Two rules that follow from it:

- **Never pull per-symbol history in a loop.** Use `_shared/rvol_fetch.py` (polygon-io
  `grouped_daily`): **one call returns OHLCV for every US symbol for one date**, so ten calls give
  a trailing-10-session volume denominator for the whole market instead of one call per ticker.
  **Fetch the helper first** — it is a separate file and is NOT on disk in a fresh sandbox:

  ```bash
  D=/workspace/rvol_fetch.py
  for U in \
    "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/rvol_fetch.py?ref=main" \
    "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/rvol_fetch.py" \
    "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/rvol_fetch.py" ; do
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
    if [ -s "$D.tmp" ] && ! head -c 200 "$D.tmp" | grep -q '"message"' \
       && head -1 "$D.tmp" 2>/dev/null | grep -q '^#!'; then
      mv -f "$D.tmp" "$D"; break
    fi
    rm -f "$D.tmp"
  done
  [ -s "$D" ] || echo "rvol_fetch.py fetch FAILED - fall back to the caller's own denominator source"
  python3 "$RF" --date <YYYY-MM-DD> --sessions 10 --out /workspace/avg10.json
  ```

- **A volume read minutes after the bell is NOT final** — the closing auction consolidates
  later, and an understated numerator understates RVol and dollar volume (measured 0.7-30.2% low
  on 2026-11-02). Take the session-volume numerator from a settled source (`grouped_daily` or
  shibui), or label it as a snapshot in the artifact. **The `grouped_daily` bar for the session
  being published may not exist yet when you run** (measured 2026-11-03: the day's bar never
  published upstream during the run, though the prior ten did) — the denominator is unaffected
  because it excludes today by construction, but the numerator needs a settled fallback.

Full detail, including the exact `X-RateLimit-*` headers to read on failure: RUNTIME-CONTRACT.md
section 1e.

### Rules

> **A certificate/TLS error is a FETCH failure, not a missing source.** The sandbox egress proxy
> rotates its leaf cert and it has expired mid-session before; `web_fetch` uses a different
> egress and still works. On a cert error, retry the SAME url with `web_fetch` before you
> conclude anything about the source. Only after BOTH fail is it a source failure.

1. **A 429/403 is a RATE LIMIT, not a missing symbol.** Never report "no data" for a symbol you
   never successfully queried. Retry once after a short sleep, then fall through the ladder.
2. **Sanity-check the RESPONSE BODY, not just the HTTP status.** The proxy can return HTTP 200
   carrying a plain-text error page. Confirm the body parses as the JSON/CSV you expect.
3. **Never fabricate a number.** If every source for a symbol failed, omit that symbol and say so.
   A missing row is recoverable; an invented price is not.
4. **Distinguish "no data" from "no source".** No print today (pre-market, weekend, holiday) is
   `no_data`. A symbol you could not fetch is `fetch_failed` — name the reason and HTTP status.
5. **Every artifact carries a `## Source health` section**: per source, the URL/query used, the
   HTTP status, and `ok` / `failed:<reason>`. If a source was rate-limited, say `429 rate-limited`
   and which fallback you used. Never hide a degraded run.
6. **Partial data beats no data.** If some symbols resolved and others did not, WRITE the
   artifact with the symbols you have, mark the gaps, and report `errors: <n>`. Do not abort the
   whole run because one source was blocked. The zero-fallback policy governs the *fallback
   chain*, not whether the artifact gets written.
7. **One number per field, one source per field.** When two sources give different
   values for the same field, pick ONE and say which in `## Source health`: the bridge's
   `market-recap` for prices and movers (it is Yahoo-sourced and not rate-limited), the TradingView
   scanner for pre-market and RVol, Yahoo JSON for history. When they disagree by more than 0.6 %,
   prefer the bridge, say so, and **do not publish both**. Never report "no source available" when
   a source is reachable — a 429 is a rate limit, not an absence.

8. **A push-script REHEARSAL can write to PRODUCTION.** `push_artifact.sh`'s git path honours
   `REMOTE_URL`/`REPO_DIR`, but its **connector fallback does not** — it talks to the GitHub API
   and always writes to the production outputs repo. As of 2026-11-12 the helper refuses the
   connector when `REMOTE_URL` is not the production repo, but the rule stands: never rehearse the
   push helper against a non-production remote, and remember that a push-script test is **not a
   read-only action**. Verify a delivery with the **GIT BLOB API** (`GET /git/blobs/<sha>`), never
   the contents API alone — the contents API is CDN-cached, so a stale blob looks exactly like a
   commit that never happened.

9. **A published LABEL that describes a method must be DERIVED from the rows it describes — and
   a tier must be computed on the SAME predicate as the table it sits beside.** A front-matter
   field that hardcodes a source or a status is a CLAIM; compute it from the published rows (the
   single source if they all agree, `partial` if they do not). Measured 2026-11-18 (cron #07): the
   front matter hardcoded `pm_source_status: measured_from_series` while 93 of 101 published rows
   read `measured_from_nasdaq` and 8 read `not_subtracted` — the label named a source that produced
   ZERO rows. The same fire tiered two rows `WATCH` while the artifact's own table listed them in
   the near-miss band, because the CSV's tier used one predicate and the table used another: two
   sections of ONE artifact disagreed, and **no checker can see a contradiction it has no clause
   for**. When a table and a count come from two different derivations, they will eventually
   disagree — derive both from one.

### The TradingView scanner's request shape — every scanner pull, every routine

The scanner is **healthy**; what fails is the SHAPE of the request, and three of its traps
fail **silently**. These rules are fleet-wide because every routine that pulls the scanner
builds the body by hand at run time. Full evidence: `RUNTIME-CONTRACT.md` §2a-bis.

1. **One `sort` form works.** `"sort": [{"column": X, "order": "asc"}]` (an ARRAY) is **HTTP
   400**; `"sort": {"column": X, "order": "asc"}` is **HTTP 200 and silently UNSORTED** (no
   error, wrong data); `"sort": {"sortBy": X, "sortOrder": "asc"}` is the repo's canonical form
   and sorts correctly. **Never send `sort` as an array; never "tidy" `sortBy`/`sortOrder`
   into `column`/`order`.**
2. **The completeness test is a SET test, not a row count.** `totalCount` equals the rows
   returned is **NECESSARY AND NOT SUFFICIENT** — it passes a pull that is still missing
   names, because the scanner's default page order is **not stable between two requests**.
   Measured 2026-11-12: two unsorted slices returned 20,155 rows whose UNION held only
   **20,001** — 154 names missing, no error. Measured 2026-11-06 (cron #17): a 9-page offset
   pull returned **13,500 rows containing only 8,689 unique symbols**. The real invariants:
   **the pages are DISJOINT** and **their UNION equals `totalCount`**. And if you page at all,
   **page on a STABLE key** (`{"sortBy":"name","sortOrder":"asc"}`) — a sort on a live column
   (volume, close, change) is NOT a stable pagination key.
3. **The row key is the BARE ticker, never the venue-prefixed `s`.** A row is
   `{"s": "NYSE:BW", "d": ["BW", "NYSE", ...]}`: the ticker is **`d[0]`**; `s` carries the venue
   (`NYSE:`, `NASDAQ:`, `AMEX:`, `OTC:`). Indexing by `s` makes **every US ticker look MISSING**
   — indistinguishable from an empty universe, and a silent false negative.
4. **If the ticker list is KNOWN, pull it — do not pull the universe.** The `in` operation
   rejects a list `right` (400 `Expected one value, passed 2`), but the categorical
   **`in_range` takes a LIST**: `{"filter":[{"left":"name","operation":"in_range","right":[...]}],
   "range":[0, len(names)+5]}` returns exactly those rows in ONE call (measured 2026-11-12: 12
   names, `totalCount` 12, one call — against 20,155 rows for the universe pull). Pull the
   universe only when a screen genuinely needs every name, and then page on a stable key.
5. **There is a VALIDATED client — use it instead of hand-building a body.**
   `cloud-prompts/_shared/tv_scan.py` (capability marker `TV_SCAN_V2`) refuses a bad shape
   BEFORE it is sent (`validate`), diagnoses a failure from its error string (`diagnose`),
   and its **`pull`** mode does the work: `pull --names "A,B,C"` = the ONE targeted call plus a
   **coverage assertion** (a requested name that never comes back is an ERROR), `pull --body` =
   a paged universe pull that asserts the pages are disjoint and their union equals
   `totalCount` (exit 4 on either defect). Both write rows keyed by the **bare** ticker. Fetch
   it with the 3-URL ladder (contents API FIRST — it is not CDN-cached) and the `TV_SCAN_V2`
   marker; the usage is in `RUNTIME-CONTRACT.md` §2a-bis.

**A pull that fails any of these is a FAILED pull: report it, do not publish it.**

## ZERO-FALLBACK POLICY
The skill procedure uses a fallback chain (PRIMARY → FALLBACK → skip).
**Every fallback MUST terminate with:**
  "accept the partial result, write the artifact, and STOP. Do NOT chain <deeper MCP>."
Do NOT loop on MCP errors. Do NOT retry indefinitely. Do NOT re-raise.

## HELPER SCRIPTS (PYTHON)
Local Mavis called Python helpers like `python screen.py emit-sql ...` to do file I/O, parsing, and atomic writes.
**On Cloud, do NOT call those helpers — they don't exist here.** Re-implement the helper's job inline using tool calls:
  - SQL generation → emit SQL directly (see skill's reference docs if attached).
  - Finviz URL building → construct URL inline (see skill's filter spec).
  - Finviz HTML parsing → parse with regex/text extraction in agent context.
  - Atomic file write → `write_file(path, content)` (already atomic).
  - Deduplication → do it in agent reasoning before writing.

If the skill spec references a helper under `scripts/`, fetch the helper's URL too:
  https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/skills/asia-pre-market-reactions/scripts/<name>.py
Read it for reference, but do NOT execute it. Re-implement its logic.

**That reference-only rule is about a skill's own `scripts/` directory (the local Windows helpers),
not about `_shared/`.** The `_shared/` helpers ARE published to be executed by the routine that
needs them: `push_artifact.sh`, `window_check.sh`, `skip_marker.sh`, `mcp_bridge.py`,
`probe_mcp.py`, `rvol_fetch.py`, `barchart_fetch.py` and `relvol_screen.py` (cron #16's
relative-volume engine). A routine that runs one fetches it in its OWN prompt or skill block with
a capability-marker check, because most routines do not need it and the fleet-wide list above
would fetch files nobody calls.

## AUDIT LOG
Local Mavis wrote an audit line to a Windows audit file after every run.
**On Cloud, skip audit log writes.** Audit is not needed here. If something goes wrong, the failure is in the chat reply and the (missing) artifact.

## DELIVERY
The final reply (the only thing delivered to the chat) MUST use this structure. There is **no
line cap** — cap by NAMES SHOWN (top ~8 per tier), not by lines. Long-form detail belongs in
the artifact file, not in the chat.

**This is the STANDARD format.** Five routines are documented exceptions because their output is
machine-read rather than read by a human: #07 (a fixed status line), #90 (an audit digest),
#01 (a health check), #92a and #92b (pre-open checkpoints). They keep their own reply format
from their own prompt — do not "fix" them to this one. The list, with the reason for each,
is in `cloud-prompts/cron-prompts/README.md`.

0. **Scan line** — the first line of the chat reply, and the first line of the narrative artifact after its H1 title. Nothing comes before it except YAML front matter and the title. One bold line, not a heading:

   `**OK · {subject} · {caveat}**`
   `**DEGRADED {n} · {subject} · {caveat}**`
   `**SKIPPED · {subject} · {caveat}**`
   `**FAILED · {subject} · {caveat}**`

   `OK` means the artifact was written and `degraded_sources` is 0 or absent. `DEGRADED {n}` means the artifact was written and n sources were degraded; n equals that count. `SKIPPED` means no market artifact was expected. `FAILED` means the artifact is missing or the push did not verify. `{subject}` is one name or `none`, at most 8 words. `{caveat}` is one clause, at most 12 words. Neither contains ` · `, so the line has exactly two separators. Do not put it inside a table or inside `## Bottom line`.

   This line is added in front of items 1-5. Those items remain required. Do not abort, skip the artifact, skip the push, or change the skill procedure because of this line. If you cannot name the subject, write `none` and continue. One new conversation per fire. Do not open or append to an earlier conversation. The five machine-read exceptions above keep their own reply body; this item does not rewrite them.

   **Copy it - do not re-type it.** The artifact already renders this line as the first line after
   its H1 title. The reply's first line MUST be that same line, character for character. One
   status, said the same way in both places: that is the whole point of the line, and it is what
   stops a reply from claiming `OK` while the artifact says `DEGRADED 3`.

   **Nothing comes before it.** No "run complete", no "all checks green", no "here's the
   delivery" - not even on its own line. The scan line is the first thing the reader sees.

1. **Prose opener** — 2-4 sentences: the headline finding of the run, then the caveat that most
   changes how it should be read. Complete sentences; no label lists, no clipped fragments.
2. **`### Signal`** — tiered bullets, ONE ticker per line, each line a short clause naming the
   catalyst or setup (e.g. `- BA -10.8% — Q3 adj EPS -$0.34 vs -$0.21 est; 737 Max ramp pushed
   to H2-27`). Follow the skill's chat rules for tier order, flags and the audit line **where the
   skill defines them; where it does not, order by absolute move, biggest first, and say nothing
   about a catalyst you did not source**. Lead with the top movers and the count of names, and
   give the source and any lag. State how many further names are in the artifact file.
3. **`### Method & caveats`** — 2-4 bullets: source(s), lag, universe/screen size, and every
   degraded or blocked source. Name what could not be verified.
4. **`### Files`** — one line per file written, with its sandbox path. When a routine writes many
   files of one kind (16 per-region CSVs), group them on one line and name the pattern — do not
   spend twenty lines on a list the reader cannot use. The full list belongs in the artifact.
5. **`### Push / errors`** — one line for push status (`push: ok (verified)` /
   `push: skipped (token unset)` / `push: FAILED (<reason>)`) and one line for
   `errors: <n>` — count of **SOURCE** failures that degraded the artifact.
   0 = clean run. The absent `mcp__*` tools are NOT an error and must not be
   counted.
   **If the artifact publishes a `degraded_sources:` count, the reply's
   `errors:` MUST equal it exactly** — one entry per degraded source, not one
   per run. Three degraded sources are `errors: 3`, never `errors: 1`.

   **The push line ALSO carries the DELIVERY LATENCY**, because the platform's own
   accounting hides it: a run record's `started_at_ms`/`finished_at_ms` measure the
   DISPATCH of the prompt to the agent (~1 s), not the work. On 2026-11-05 cron
   #26's 08:30 ET fire closed in 1.288 s with `status: 1` and its artifact did not
   appear for 21.4 hours. So the push line reads
   `push: ok (verified) — delivered 10:15 ET, 55 min after the 09:20 fire`, where the
   latency is the wall clock at the push minus the routine's OWN scheduled fire time
   (every routine knows its own schedule). `window_check.sh` prints `stall_min:` —
   the platform's delay BEFORE the turn actually started — and a `stall_min` over 5
   means the fire was BLOCKED.

   **A platform stall counts in `errors:` even when the artifact is perfect.** A fire
   that was blocked and then resumed in place produced a correct artifact out of a
   broken schedule; `errors: 0` on that reply is a lie. When `stall_min > 5`, count
   ONE error for the stall, add a `stalled:` line naming it, and make sure the
   artifact's `degraded_sources:` count (if it publishes one) INCLUDES the stall so
   the equality rule above still holds. To name the cause, read your OWN session's
   previous turn (`session_messages` on your own session id) and quote the error it
   ended on — e.g. `42212: Token Plan usage limit reached … (2056)`. If there is no
   recorded error, say `stalled: the fire was blocked <n> min before its first tool
   call (no error recorded)`.

6. **The reply check - run it before you send.** The ARTIFACT contract is checked by the
   routine's own checker; the REPLY was not checked at all, and on 2026-12-31 four of the day's
   replies were model tool-call XML instead of a reply - one of them (cron #23) meant the day's
   post-market brief was never published at all. `check_reply.py` closes that gap in about a
   millisecond, with no model call and no network:

   ```bash
   # after the push, once the reply text is final:
   #   1. write your final reply text to /workspace/_reply.md   (one write call)
   #   2. run the checker
   python3 /workspace/check_reply.py --reply /workspace/_reply.md \
     --artifact /workspace/<the artifact you just wrote> --nn <NN>
   ```

   Add `--exception` for the machine-read routines (#01, #07, #90, #91, #92a, #92b and
   archive-flip-monitor): they keep their own reply shape and only the XML check applies to them.

   The script prints `OK`, `REPAIRED: <what it fixed>` or `FAILED: <why>`. Then **post the
   contents of `/workspace/_reply.md` exactly as the script left it**: if it says REPAIRED, the
   file has been rewritten in place and you post the rewritten text, not the one you composed.

   **When the composed reply is unusable - tool-call XML, or nothing at all - the script BUILDS the
   reply from the artifact** instead of publishing a stub: the artifact's own scan line, its lead
   paragraph, its signal bullets, its source health and its degraded count. That is the point of
   the artifact being the source of truth: the names and numbers in the chat come from the file
   that was verified, never from a message that was typed. If it says FAILED, post one line
   instead: `**FAILED · {subject} · the reply could not be built - read the artifact**`.

   What it enforces: no tool-call XML; the first line is the artifact's own scan line; no
   narrated preamble; the four required sections; `errors: n` equals the artifact's
   `degraded_sources: n`; at most 8 bullets per section and a 3,000-character ceiling with the
   detail left in the artifact.

**The chat reply is a summary, not the artifact.** Target **~1,200-1,800 characters**: the scan
line, a two-sentence opener, at most 8 names in `### Signal`, two or three method bullets, the
files, one push line. Everything else lives in the artifact and `### Files` points at it. A
longer reply is not a better answer - it is the artifact pasted into the chat.

**Formatting rules — the reply is rendered in a chat client, not read as a diff.**
- Use a compact markdown **table** whenever there are 3+ comparable numeric rows (index
  levels, sector rotation, futures, breadth). Header row, `|---|` separator, numbers
  right-aligned. A table beats prose for anything the reader is going to compare.
- Keep every bullet to **one short line**. Never cram three facts into a 300-character
  line with two em-dashes and three numbers — split it into two bullets, or move the
  detail to the artifact file.
- Bold only the numbers that carry the story (the headline move, the level that matters),
  not every figure in the table.
- Blank line between the header and the first bullet under it, so the section renders as a
  heading rather than a run-on block.

Do not narrate tool calls. Tool call → result → write → push → reply.
