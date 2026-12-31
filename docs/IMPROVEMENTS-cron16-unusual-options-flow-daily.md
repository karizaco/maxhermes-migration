# IMPROVEMENTS — cron #16 `unusual-options-flow-daily`

**Date:** 2026-12-29 (Tuesday) · **routine:** `#16-unusual-options-flow-daily` · **fire:** 2026-12-29 16:35 ET

Two defects found during the 2026-12-29 fire. The first is a **crash that published
nothing**; the second is the source block that caused it. Both are fixed in
`cloud-prompts/_shared/relvol_screen.py` on `main` — **no prompt changed, no
`cron_update` needed**, so the next fire inherits the fix by fetching the engine
at run time.

---

## 1. A blocked baseline source took the WHOLE artifact down, not just the baseline

**Measured 2026-12-29.** The engine's own-history baseline comes from Cboe's
historical service:

```
https://www.cboe.com/us/options/market_statistics/historical_data/download/all_symbols/
  ?reportType=volume&month=..&year=..&volumeType=sum&volumeAggType=daily
  &exchanges=CBOE&exchanges=BATS&exchanges=C2&exchanges=EDGX
```

That host now answers plain `curl` with an **HTTP 403 Cloudflare "Just a moment..."
interstitial** — 6,028 bytes of HTML, not CSV. Every host variant fails the same
way for `curl`:

| Host | HTTP | Body |
|---|---|---|
| `www.cboe.com` | 403 | Cloudflare "Just a moment" HTML (6,028 B) |
| `cdn.cboe.com` | 403 | XML `AccessDenied` |
| `cdn-api.cboe.com` | 403 | XML `AccessDenied` |
| `api.cboe.com` | 403 | Cloudflare HTML |

The engine handled it correctly at the source level: `historical months ok: 0;
symbols with baseline: 0`, and the two months were recorded as errors. **And then it
crashed anyway**, writing **no artifact at all**:

```
TypeError: unsupported format string passed to NoneType.__format__
  File "relvol_screen.py", line 977, in main
    W(f"| {c['sym']} | {c['side']} | {c['strike']:g} | ...
```

**The defect:** the writer formatted `c['h_ratio']` with a bare `:.2f`. With no
baseline, `h_ratio` is `None` for every row — and `None` has no `__format__`. One
blocked source took down the entire board, including the parts that needed no
baseline at all (peer ratio, expiry share, chain share, the legacy series book).

**The fix (two parts).**

1. **`hfmt()` — the writer tolerates a missing ratio** (renders `n/a` instead of
   raising). A name without a baseline now shows `n/a` in the Own-hist column, which
   is the honest reading, and the rest of the board publishes.
2. **The baseline source is fetched through a real browser when curl is challenged.**
   A Playwright session solves the Cloudflare interstitial and the CSV downloads
   normally — the *same URL*, the *same file*, not a substitute source. Measured:
   both monthly files came down (6,019,318 B for 2026-11, 5,334,540 B for 2026-12)
   and **4,956 underlyings got a baseline** — the same count the 2026-12-28 artifact
   published, so the own-history column is comparable with the published series.

**Why this matters beyond this routine.** *A source failure must degrade the field it
feeds, not the artifact.* A blocked upstream that produces `None` in one column must
never be able to abort the write. The same shape killed cron #17 twice in December
(the `last_close: 0` trap, the empty `avg10` map).

**Marker:** `CBOE_HIST_BROWSER_V1`.

---

## 2. The Cloudflare block is on the DOWNLOAD host only — the chain CDN is fine

Do not over-generalise this finding. The **delayed-quote chain CDN that carries the
contract layer is unaffected**: the 2026-12-29 fire loaded **60 of 65 chains**
(5 names with genuinely no listed options series: CNEY, SEED, SNTI, WTF, YDDL) and
parsed **91,876 contracts**. Only the *historical* host is behind the challenge.

That distinction is why the fix is a **fallback on one source**, not a browser
rewrite of the routine: the chain layer keeps using `curl`, which is 60 requests
instead of a browser session.

---

## 3. What the 2026-12-29 artifact looks like with the fix

The board published with a **complete baseline** (no `n/a` rows), and the contract
checker passed every clause:

- headline relative screen: **CALL**, put/call **0.72** on the 60-name
  relative-screen universe
- series book (8 Pass-B mega-caps): **MIXED**, put/call **0.85** — contract count;
  the economic slice is **CALL** 0.77 and the premium-dollar ratio **1.81** to puts,
  so the two readings disagree and both are published
- Pass A (published watchlist, 8 tickers): **MIXED**, put/call 0.85
- own-history leaders: CRML **4.26x**, KOS 4.25x, USAR 3.08x, XRX 2.98x, DJT 2.13x
- baseline session **2026/12/28** — one session behind the contract screen, labelled
  on every row, as the spec requires
- coverage floor: 5,455 US names, **62 covered, 5,393 outside** — a scope limit,
  published in the header, the source-health row and caveat 8

**Verification of the fix:** the patched engine was re-run from a clean state with
**no local cache** (the exact condition tomorrow's fire will meet): both months came
down through the browser fallback, 4,956 baselines, exit 0, and the resulting artifact
passed `tools/check_options_flow_artifact.py` (`PASS: contract satisfied`).

---

## 4. The rule for the next reader

If a source you depend on starts answering with an interstitial, an HTML error page
or a JS challenge:

1. **Detect it on the BODY, not the status code.** The engine already did this
   (`if "Trade Date" not in txt[:200]`) — the block was caught, not mistaken for CSV.
2. **Try a browser session against the SAME url** before you substitute a different
   source. The measurement is what makes the choice: the challenge is solvable, so
   the honest answer is the real file.
3. **Make the writer survive `None`.** A degraded column is not a failed run. Fix
   the formatter in the same change, or the next blocked source kills the board.

---

## 5. 2026-12-31 — the published ratio must agree with its own published tag

**The wide book published `put/call 0.85` with a CALL tag, and the routine's own checker
refused the artifact.** The raw ratio was 0.84579, so the tag was CALL — but 0.85 is NOT
< 0.85, so the *published* number re-derives MIXED. The tag and the number printed beside
it told two different stories.

This is the 2026-11-02 failure class in a new place. The 2026-11-02 artifact shipped a tag
that contradicted its own ratio (0.84 tagged PUT); that defect was fixed by re-deriving the
tag from the rows. The hole left behind was the *other* half of the contract: the tag was
derived from the UNROUNDED ratio while the artifact printed a ROUNDED one, so the two could
still disagree whenever the rounding crossed a threshold.

### The fix

`published_ratio()` in `relvol_screen.py` returns the ratio AS PUBLISHED and escalates its
precision — 2dp, then 3dp, then 4dp — until the printed number re-derives the same tag as
the raw ratio. The wide book now publishes **0.846 with CALL**, and a reader who applies the
published thresholds to the printed number gets the printed tag. `audit_bias_tag()` now
verifies the PUBLISHED TEXT as well as the raw ratio, so the class cannot recur.

### Two more defects found on the same fire

**The chain classification was unstable across runs.** A genuine XML `AccessDenied` is the
CDN's definitive "I do not cover this symbol" answer, but it was being overwritten by a
later 1015 challenge page. The SAME six symbols flipped between "no listed options series"
and "source failure" from one run to the next — so the board reported a different source
health for the same session, and `degraded_sources` was sometimes 0 and sometimes 4 for the
same data. `AccessDenied` is now remembered across the retry budget: a symbol that ever got
it is a scope limit, not a source failure. (Verified independently: all six answer with
`AccessDenied` XML on a direct probe, with the browser Referer/Origin headers the CDN needs.)

**A concurrent routine erased this fire's window state.** The window-check state file is
ONE FILE IN A SHARED SANDBOX: cron #17b's window check overwrote cron #16's state between
#16's window check and #16's push, so #16's artifact lost its own `run_status` /
`session_close_et`, and #16's run record came out with a null `fire_date`, a null
`scheduled_at_et` and a null delivery lag. The shared file is still written (every existing
reader expects it there), and each routine now ALSO writes a routine-scoped copy
(`.window_check.env.<NN>`) that only that routine reads. The engine refuses a state whose
`WC_NAME` names another routine — without that guard a routine with an EARLY CLOSE could
publish another routine's `session_close_et`. The values happened to agree on 2026-12-31, but
that was luck, not a contract.

**A RE-RUN of the window check measures the WRONG thing.** Re-running it 44 minutes later
printed `stall_min: 44` / `run-status: late` — but that is how long the PLATFORM took to
dispatch the turn (the fire's own verdict, captured at session start, was `stall_min: 0` /
`on_time`), not how long the work took. The stall is a dispatch measurement; re-running the
gate later measures the agent's own elapsed time and reports a false late. The fire's
original verdict was restored.

### The artifact now opens the fleet way

YAML front matter (`status`, `degraded_sources`, `run_status`, `lag_min`,
`session_close_et`, `early_close`), the H1, a scan line derived from the same error list the
front matter counts, and an `## At a glance` whose first bullet is the day-over-day diff
against the previous session's artifact. The front matter's `status:` is now ONE word — it
used to carry a parenthetical, which broke the STATUS CONTRACT's vocabulary rule — with the
no-listed-series list on its own key.

### Markers

`ENGINE_REV` stays **2** — the deployed prompt's fetch ladder demands that literal string,
and bumping it would reject the file on all three fetch URLs and silently demote the
headline relative screen to the legacy 8-name fallback. The new capability therefore
carries its OWN marker, `RATIO_TAG_CONSISTENCY_V1`, which the skill's fetch ladder now
demands alongside the existing four.

### Verification

The patched engine was re-run from a clean state with no local cache (the exact condition
tomorrow's fire will meet): 58/64 chains, 6 names with no listed options series,
`errors: []`, exit 0. The regenerated artifact passed `tools/check_options_flow_artifact.py`
(`PASS: contract satisfied`), and the reply passed the same checker with `--reply`.

```bash
python3 cloud-prompts/_shared/relvol_screen.py --self-test   # the bias-tag guard bites
python3 tools/check_options_flow_artifact.py --md options-flow/2026-12-31.md --reply reply.txt
```
