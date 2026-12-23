# IMPROVEMENTS — cron #10 `stock-screener-breadth-snapshot`

## 2026-11-10 — the front-matter `cross_reference` shipped a literal `<date>` placeholder, and the checker never looked at the field

### Context — the 2026-11-10 14:00 ET fire

The run itself was clean: window check OK (`fire-date: 2026-11-10`, `replay: no`, `stall_min: 3`),
the reference helper `scripts/breadth_metrics.py` computed the settled layer in 6 bridge calls with
every paged series asserting `rows_kept == rows_passing`, and the settled numbers were

- data_date **2026-11-09** (shibui is T+1), universe **911 names** (NYSE/NASDAQ/AMEX, cap > $10B)
- breadth **67.84%** above the 20-DMA, 1-year percentile **90.8**, band `ABOVE_NORMAL`
- divergence **+27.84 pp**, band `BROAD` (2 of 5 index ETFs above their own 20-DMA)
- advance/decline **765 / 143 / 3**, ratio **5.35**, 10-session net **+739**, ADL slope **+40.35/session**
- live tape (2026-11-10, open): SPY -0.60%, QQQ -1.13%; VIX **20.42 / VIX3M 21.33** (ratio 0.958)

### The defect

`render_markdown()` in `cloud-prompts/skills/stock-screener-suite/scripts/breadth_metrics.py`
hardcoded the front-matter line:

```python
'cross_reference: "end-of-day counterpart: daily-screens/<date>/breadth.md (cron #09, 18:30 ET)"',
```

So every artifact published the **literal template string** `<date>` — a path that points at
nothing. Two things made it survive:

1. The **checker did not assert the field at all**. `REQUIRED_FRONTMATTER` covered the regime
   flags and `data_date` / `live_date` / `breadth_universe`, and `cross_reference` was not in the
   list, so no check could fail on it.
2. The prompt's own SELF-DESCRIPTION block spells the field with the same `<date>` placeholder, so
   the placeholder reads like the intended literal rather than an unfilled template.

The 2026-11-10 artifact was repaired by hand after rendering (the line was rewritten to
`daily-screens/2026-11-10/breadth.md`) and the pushed file was verified byte-identical to the
remote.

### Which date is the right one?

The end-of-day counterpart of an **intraday** read is the directory of the **fire** date: cron #09
fires at 18:30 ET on the SAME session and writes `daily-screens/<fire_date>/breadth.md`. The
settled `data_date` is one session back (shibui is T+1), so pointing the cross-reference at
`daily-screens/<data_date>/breadth.md` — as the 2026-11-10 TL;DR caveat first did — names the
wrong artifact: that file is the *previous* session's end-of-day read, and this fire's own
counterpart does not exist yet at 14:00 ET.

### The fix (in the repo, so it lands on the next fire with no `cron_update`)

1. `scripts/breadth_metrics.py` — the front matter now renders the live/fire date:

   ```python
   f"cross_reference: \"end-of-day counterpart: daily-screens/{live.get('live_date') or data_date}"
   f"/breadth.md (cron #09, 18:30 ET)\"",
   ```

2. `tools/check_breadth_artifact.py` — `cross_reference` is now a required front-matter field and
   it is asserted, not merely present:
   - the value must contain a concrete `YYYY-MM-DD` (the literal `<date>` is a FAIL),
   - and it must contain the `live_date` (the fire date's counterpart), so a cross-reference that
     names the settled session's directory is a FAIL too.

3. Fault injection, both directions, on the 2026-11-10 artifact:
   - the shipped artifact → `OK: breadth artifact contract breadth-artifact-v1 satisfied`;
   - the same artifact with `<date>` substituted back in → `FAIL … the literal `<date>` placeholder
     must not ship`.

### Carry into the next run

- The **TL;DR caveat bullet is agent-supplied** (it lives in the `live` layer, not in the
  renderer), so the next run must point it at `daily-screens/<fire_date>/breadth.md` and not at
  the `data_date`'s directory.
- The prompt's SELF-DESCRIPTION block still writes `daily-screens/<date>/breadth.md`. It is
  harmless once the renderer supplies a concrete date, but a future edit to the prompt should
  make the placeholder explicit (`<fire date>`) so nobody reads it as a literal again.


## 2026-11-23 — a pinned volatility bar was labelled a replay on a LIVE fire

**What fired.** Cron #10's 14:00:05 ET fire ran on time (`stall_min: 1`) and the live layer
was a genuine live pull. The settled layer was shibui's newest ingested session, **2026-11-20**
(Friday's rout: 16.74% of the 860 large caps above their 20-DMA, percentile 1.2; 174 advancing
against 682 declining; divergence +16.74 pp BROAD).

**The defect.** `breadth_metrics._vix_from_yahoo()` labelled the pinned volatility pair:

    "session_mode": ("replay — reconstructed from the pinned %s bar at the fire clock "
                     "(the live print is no longer available)" % interval) if want_time ...

`want_time` is set whenever the caller pins the pair to the fire clock — which the procedure
does on EVERY fire, live or replay. On the 2026-11-23 fire the pair came from the **13:45
five-minute bar of a session that was still trading**, so the label claimed the live print was
"no longer available" about a print that was the live one. A reader would take "replay" to mean
"this artifact is a reconstruction", which is the opposite of the truth on an on-schedule fire.

The 2026-11-23 artifact did not ship the string (the Agent wrote its own volatility block), but
the next fire would have, because the label is in the helper.

**The fix (in the repo, so it lands on the next fire with no `cron_update`).**

1. `scripts/breadth_metrics.py` — the label is now DERIVED from the feed, not from the
   presence of a fire clock:

   ```python
   def _vix_session_mode(interval, want_time, pinned_stamp, latest_day_stamp) -> str:
       if not want_time:            return "regular hours — live print …"
       if interval != "5m":         return "daily bar — the intraday print … is no longer in the feed …"
       if latest_day_stamp > pinned_stamp:
                                   return "replay — reconstructed from the pinned … bar …"
       return "regular hours — live print (… pinned to the fire clock; it is the latest bar …)"
   ```

   `latest_day_stamp` is the last bar the feed carries for that session, computed from the two
   series' shared bar stamps — so "replay" now means what it says: the feed has moved past the
   fire's print.
2. `scripts/test_breadth_session_mode.py` — an offline test with no network access, asserting
   all four branches (live pin, replay pin, daily-bar fallback, no fire clock). It fails if the
   label regresses to "replay whenever a clock was supplied".
3. `SKILL.md` §3.5.5 — the procedure now says the `session_mode` string is raw material, not a
   sentence to paste verbatim, and that the published volatility block must state the quote time
   and whether the print is live or reconstructed.

**Also measured on this fire (no code change needed).** The Cboe delayed-quote CDN answered
**HTTP 403** (Cloudflare interstitial) for every User-Agent — the Yahoo fallback path is the
only working route from this egress, and it served both `^VIX` and `^VIX3M` from the same
five-minute bar. `shibui` over the MCP-over-HTTP bridge answered normally; the MCP probe
reported `catalog_ok total=135 finance_tools=0`.

## 2026-12-18 fire — the ADL LEVEL rolls with its window, and the divergence band can invert in one session

Two measurement facts that the artifact contract does not currently warn about. Both are published
correctly; both are easy to misread on a fast read.

**1. The cumulative ADL is a rolling 60-session level, so it is NOT comparable fire-to-fire.**
The helper's A/D window is 60 sessions, so it rolls one session forward on every fire and the base
date moves with it. The 2026-12-17 fire published a cumulative ADL of **-714** from base
**2026-09-22**; the 2026-12-18 fire published **+193** from base **2026-09-23**. Nothing happened in
the market between those two publications beyond one session — the BASE moved.

*What the artifact now does:* quotes the ADL level with its base date, compares the SLOPE across
fires (-192.12 vs -220.99 net advances per session on 2026-12-18 — window-consistent), and puts the
base-date roll in `## Flags` as a reader warning, not only in the method note. The ADL slope is the
comparable quantity; the level is not.

**2. `breadth_divergence` is a RATIO of two populations, so it can flip band without participation
collapsing.** On the settled 2026-12-17 session the large-cap universe rose to **36.09%** above its own
20-DMA while the five index ETFs jumped from **0 of 5 to 3 of 5** above theirs (SPY, QQQ, QQQE) on
Thursday's chip-led +3% melt-up. The spread collapsed from **+26.84 pp (BROAD)** to **-23.91 pp
(NARROW)** in one session — a 50.75 pp swing in the metric while the breadth LEVEL rose by 9.25 pp.

*What the artifact now does:* explains every band by its TWO legs (the universe's share and the index
ETFs' share) rather than by the direction of the spread alone. A reader who sees "NARROW" without
"3 of 5 index ETFs above their 20-DMA" will conclude participation collapsed. It did not: the same
session's advance/decline tally was **719 advancing / 163 declining / 2 unchanged**, ratio **4.411** —
the strongest session of the window.

**Also measured on this fire (no code change needed).** The Cboe delayed-quote CDN answered
**HTTP 403** (Cloudflare) for every User-Agent again — the Yahoo pinned fallback is the only working
route from this egress. The bridge's internal CNBC cross-check on `^VIX` disagreed with the Yahoo
print by **-0.78%** (17.85 at 14:01:01 ET vs the published 17.99), outside its 0.5% tolerance, while
the bridge's own Yahoo-sourced `^VIX` print matched the published pair exactly — the published pair
stays the single pinned Yahoo bar and the disagreement is flagged rather than smoothed away. The
universe moved 875 → **884** names, and the rebuild of the 2026-12-16 session read **26.84%** /
**504 / 376 / 3** on 883 names against the previous fire's published **26.86%** / **498 / 374 / 3** on
875 — the drift is disclosed in the artifact rather than reconciled away.


## 2026-12-23 fire — `vix_stable` means two different things, and "first positive slope" is not what the window shows

The 2026-12-23 14:00:02 ET fire itself was clean (window check OK, `stall_min: 0`, live tape 33/33
agreeing with the bridge's own CNBC cross-check). The defects below are in the DESCRIPTIONS the run
writes around the numbers — each one would have been a plausible, false claim in the artifact.

### 1. `vix_stable: true` does not mean "two pulls agreed" when the pair came from the Yahoo fallback

`breadth_metrics.py` pulls the Cboe CDN **twice** and computes `vix_stable` only when both pulls
are non-null AND agree within 0.01 on both symbols. But when the CDN is blocked — HTTP 403 from
this egress on every fire since 2026-11-19 — the fallback `_vix_from_yahoo()` **hardcodes
`"vix_stable": True`**, because it reads a single pinned bar and has no second pull to compare
against.

*Measured 2026-12-23:* the CDN returned null on both fetches, the fallback served
**VIX 15.89 / VIX3M 19.37** from the 13:46:46-stamped 5-minute bar (closed 13:51:46 ET), and the
published flag still read `vix_stable: true`. The first draft of the artifact rendered that as
"two pulls of the pair agreed" — a claim about a check that never executed.

*What the artifact now says:* the flag is true, but it comes from the Yahoo fallback path, which
reads ONE bar; the Cboe two-pull agreement test never ran. This is the same class as the fleet
rule that a published LABEL must be derived from the rows it describes: the flag is a claim about
a check that did not happen. A reader who trusts "stable" is trusting an untested assertion.

**This is a code defect, not just a wording defect.** `_vix_from_yahoo()` should either pull the
pinned bar twice and compare, or set `vix_stable: null` (rather than `True`) so the renderer can
say "not tested" instead of "agreed".

### 2. The ADL base date moves with the UNIVERSE REBUILD, not only with the 60-session window roll

The 2026-12-18 entry above documents that the cumulative ADL base date moves as the 60-session A/D
window rolls. The 2026-12-23 fire shows a **second, larger** cause: the base date jumped
**2026-09-25 → 2026-09-28** in one fire — a THREE-session move — because the universe rebuilt from
891 to 889 names and the A/D series' first session moved with it. A one-session window roll would
have moved it by one session.

*What the artifact now says:* the ADL is a level from **2026-09-28**, the base date moves with the
universe (it read 2026-09-25 in the last fire), so the ADL LEVEL is not comparable across fires,
and the 10-session SLOPE plus `ad_net_10d` are the comparable quantities — same rule, one more
cause.

### 3. "First positive slope in the published 10-session window" was false — the window already held one

The published ADL window is 10 sessions. The slope was **+47.2 on 2026-12-09**, then negative for
eight straight sessions (2026-12-10 → 2026-12-21, bottoming at -223.71 on 2026-12-16), then
**+35.52 on 2026-12-22**. The first draft called today's positive slope "the first positive slope
in the published 10-session window" — but 2026-12-09's +47.2 sits inside that window.

*What the artifact now says:* "the first positive slope since 2026-12-09, after eight straight
negative sessions". **The rule: read the slope column out of the CSV and count the negatives
before asserting any superlative about it.** A superlative is a quantified claim about the whole
series, and the series is right there.

### Also fixed — the sector-leader line mixed a non-sector ETF into the "11 sectors"

The live tape table carries **XBI (SPDR S&P Biotech)** alongside the 11 SPDR GICS sector ETFs, and
the first draft listed XBI (+0.83%) among "the 11 SPDR sectors are higher, led by ...". The
artifact now names the 11 sectors and their leaders separately (XLI +1.03%, XLRE +0.81%, XLB
+0.79%, XLK +0.72%, XLV +0.71%; laggards XLY +0.19%, XLC +0.29%, XLE +0.29%) and mentions XBI as
a 12th line in the table, not one of the sectors.

**Source-health note (no code change needed).** The Cboe CDN answered **HTTP 403** again; the
Yahoo pinned fallback remains the only working route from this egress. The universe moved 891 →
**889** names, and the rebuild of the 2026-12-21 session read **46.01%** / **569 / 318 / 2** /
**-13.99 pp** against the previous fire's published **46.13%** / **570 / 319 / 2** / **-13.87 pp** —
the drift is disclosed in the artifact rather than reconciled away, and the whole series is rebuilt
on the current universe.
