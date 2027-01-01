# Daily desk digest — procedure

DAILY_DIGEST_PROCEDURE_V1

The procedure for cron **#93 daily-desk-digest** (23:20 ET, Mon-Fri). Fetched at RUN time by the
routine's prompt, so a fix here lands with the next fire and needs no redeploy.

**What this routine is.** The fleet runs ~29 routines on a trading day and every one of them opens
its own conversation. This one is the thread a human actually reads: it condenses the day's board
into a single message. It **publishes no new market data, computes no numbers, and changes no other
routine's artifact.** It reads what the fleet already produced and says what happened. If it cannot
find the day's board, it says so — it never invents a board.

---

## STEP 1 — the inputs

The outputs repo is `karizaco/minimax-cloud-outputs`, branch `main`. Read it with the contents API
(authoritative, not CDN-cached) or a shallow clone. `DATE` is the `fire-date:` the window check
printed — never the wall clock.

| File | What it is |
|---|---|
| `derived/DATE/today.md` | the fleet board for the session: every routine's state, what changed since yesterday, and the links. **The digest's spine.** |
| `derived/DATE/exceptions.md` | the day's exceptions: late fires, degraded artifacts, status disagreements, cross-routine conflicts |
| `derived/scorecard.md` | are the routines' calls holding up, across sessions |
| `derived/run-ledger.md` | who delivered, and when |

`derived/` is rebuilt by the `rebuild-derived` GitHub Action at 04:00 UTC (23:00 ET) — twenty
minutes before this fire — so the board for tonight's session is normally already there.

**If `derived/DATE/today.md` is missing, or its `**Built:**` stamp is not today, the board is
STALE.** Say so in the reply's caveat and fall back to the day's own artifacts: list the repo tree
for `DATE`, read each artifact's scan line (the first `**OK · ...**` / `**DEGRADED n · ...**` line
after its H1) and build the fleet table from those. Never publish a board you did not read.

## STEP 2 — the digest

The artifact is `daily-digest/DATE.md`. It is a **condensation, not a copy**.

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
## Fleet state              (table: slot, routine, state, one-line note)
## What the routines found   (the cross-cutting findings, each credited to the routine that found it)
## Exceptions               (late / degraded / missing / conflicting - link to exceptions.md)
## Where to read more        (the day's artifacts, by phase)
```

Rules:

- **Every number and every name comes from a file you read.** Copy, never re-derive. If two
  routines disagree, say they disagree and point at both — a disagreement is information.
- The **scan line is the first line after the H1**, and its state must match what the board says:
  `**OK · daily desk digest · {caveat}**` or `**DEGRADED {n} · daily desk digest · {caveat}**`,
  where `n` is the number of degraded inputs you actually hit (a missing board, a stale board, an
  unreadable exceptions file).
- `degraded_sources:` in the front matter is that same count, and the reply's `errors:` line MUST
  equal it exactly. The reply check enforces the equality.
- Keep it SHORT: one table, the findings more than one routine saw, the exceptions, the links. The
  detail stays in the other artifacts — link, do not paste. The chat reply is ~1,200-1,800
  characters; the artifact may be longer but must still be a summary, not a re-run of the day.

## STEP 3 — the push

Push `daily-digest/DATE.md` to `main` with the shared helper, then verify:

```bash
sh /workspace/push_artifact.sh --out daily-digest --add daily-digest/$DATE.md --branch main --nn 93
sh /workspace/verify_delivery.sh --path daily-digest/$DATE.md
```

The push line in the reply carries the delivery latency the way the shared `## DELIVERY` block
requires (the wall clock at the push minus this routine's own fire time). If the push fails, write
the artifact to the session sandbox and reply with its path; retry once at most. A push that exits 0
is not proof — `verify_delivery.sh` is.

## STEP 4 — the reply

The shared `## DELIVERY` block governs the reply: the scan line (the artifact's own), a two-sentence
opener, the day's findings as bullets, the exceptions, and where to read more. Then run
`check_reply.py` and post what it leaves in `/workspace/_reply.md` — the script enforces the format,
copies the scan line from the artifact, and repairs a reply that would otherwise carry model
tool-call XML into the chat.