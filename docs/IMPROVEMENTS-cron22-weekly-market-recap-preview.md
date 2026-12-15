# IMPROVEMENTS — 2026-12-15: cron #22's weekly brief carried a false "no watchlist" line, and three of its five degraded sources had free replacements

- **Date:** 2026-12-15 (reviewing the 2026-12-13 17:47 ET fire)
- **Scope:** cron #22 `weekly-market-recap-preview`, skill spec
  `cloud-prompts/skills/agentic-weekly-brief/SKILL.md`.
- **Trigger:** the 2026-12-13 fire published `## Source health` with **five** degraded sources.
  Reviewing them for a fix, **one of the five was not a source failure at all** — it was the
  routine publishing a claim about a file that it had never looked for in the right place.
- **Status:** fixed in the routine's own skill spec (§1 index history, §2 sector table,
  §3 watchlist, plus a new `## Known source realities` section and two new hard rules). The skill is fetched at RUN time, so
  the next fire picks this up with **no `cron_update` and no prompt drift**. The deployed cron #22
  prompt was NOT touched, and **no price, weekly % or index level the brief published was wrong** —
  the defects were a false source-health line, a missing section, and two corroborations that
  could not be obtained.

---

## 1. The one that was a bug, not a degraded source: the watchlist was published all along

The 2026-12-13 artifact said, in §4 and again in `## Source health`:

> `research/watchlist.yaml` **does not exist in the Cloud runtime** (it lives only on the local
> Mavis host).

**That was false, and it had been false since 2026-11-06.** The watchlist is a **published file**
on the outputs repo:

```
https://raw.githubusercontent.com/karizaco/minimax-cloud-outputs/main/refs/watchlist.yaml
```

Measured 2026-12-14: **HTTP 200, 2,348 bytes**, 8 tickers — `AAPL, MSFT, NVDA, GOOGL, AMZN`
(all `earnings_flag: true`), `IWM, GLD, TLT`. The file's own header says it was published on
2026-11-06 precisely so the Cloud runtime could read it, and `research/watchlist.README.md` in
the migration repo records the move and the rationale.

**Why the routine got it wrong:** cron #22's skill spec pointed at `research/watchlist.yaml` — the
local Windows Mavis host path — and carried a `> **Cloud adaptation.**` note saying the file "does
not exist in the Cloud runtime", instructing the routine to omit the section. That note was true on
2026-11-05 and stale from 2026-11-06 onward. **Cron #26 (`agentic-pre-market-brief`) and cron #23
(`agentic-post-market-brief`) already fetch `refs/watchlist.yaml`** — the fleet had solved this
and #22 never picked it up. Checked at review time: neither #22's skill spec nor its prompt
mentions `refs/watchlist.yaml`, and #19's and #16's specs do not either (they use the file
differently or not at all).

**Cost of the bug:** one missing section per fire, plus a **false statement in the artifact** —
which is worse than a missing section, because `## Source health` is the audit trail.

**Fix:** §3 of the skill spec now fetches `refs/watchlist.yaml` exactly as #26 does, publishes the
section on HTTP 200, omits it on 404, and **separately** publishes the deployed universe as its own
labelled section. The universe is not the watchlist and the two must never be presented as the
same thing.

## 2. The TradingView sector-index filter is a dead end, and it cost four fires

§3 of the 2026-12-13 artifact reported:

> TradingView's US sector-index ranking was not retrievable this run — the scanner returned
> `totalCount: 0` for a `type=sector` filter (the same defect as the previous two fires)

**The root cause is not a request shape.** Measured 2026-12-14, the `/america/scan` market was
probed for the types it actually serves:

| types present | count in a 120-row sample |
|---|---|
| `stock` | 63 |
| `fund` | 50 |
| `dr` | 7 |
| `sector` | **0** |

**There is no `sector` type in this market.** Every filter shape tried returns `totalCount: 0`
(`type=sector`, `type=match`, and a `sector not_empty` variant that the validated client
refused locally as malformed). The scanner also does not serve index symbols — `^GSPC`, `SP:SPX`,
`SP:SPX500-45` and eleven `S5*` sector-index tickers all came back missing — so **the weekly
brief's index and sector legs can never be sourced from the scanner**, whatever the filter.

**But the scanner does expose a `sector` column on stocks.** The missing sector leg can therefore
be built from constituents: one pull of `change|1W`, `market_cap_basic`, `sector` and
`exchange` for every US-listed stock above a market-cap floor, then a **cap-weighted** weekly
return per industry. Measured 2026-12-13 (2,044 US-listed names >= $2bn):

| TradingView industry | constituent cap-wtd 1W % | GICS proxy | proxy 1W % | delta | names |
|---|---:|---|---:|---:|---:|
| Energy Minerals | **-6.51%** | XLE | **-6.50%** | -0.01 | 50 |
| Health Technology | **-3.22%** | XLV | **-3.19%** | -0.03 | 176 |
| Non-Energy Minerals | -5.06% | XLB | -5.19% | +0.14 | 66 |
| Process Industries | -5.00% | XLB | -5.19% | +0.19 | 56 |
| Consumer Non-Durables | -3.27% | XLP | -3.61% | +0.34 | 73 |
| Technology Services | -2.43% | XLK | -2.95% | +0.51 | 201 |
| Electronic Technology | -2.06% | XLK | -2.95% | +0.89 | 158 |
| Health Services | -3.76% | XLV | -3.19% | -0.56 | 34 |
| Industrial Services | -4.72% | XLI | -4.17% | -0.55 | 68 |
| Transportation | -4.49% | XLI | -4.17% | -0.32 | 56 |
| Producer Manufacturing | -5.16% | XLI | -4.17% | -0.99 | 119 |
| Utilities | -4.47% | XLU | -5.85% | +1.38 | 78 |
| Finance | -2.26% | XLF | -3.79% | +1.53 | 589 |
| Distribution Services | -2.37% | XLI | -4.17% | +1.80 | 33 |
| Retail Trade | -1.86% | XLY | -3.90% | +2.05 | 68 |
| Communications | +5.96% | XLC | +2.73% | +3.24 | 21 |
| Commercial Services | +0.24% | XLI | -4.17% | +4.41 | 57 |
| Consumer Services | +1.13% | XLY | -3.90% | +5.03 | 89 |
| Consumer Durables | -11.19% | XLY | -3.90% | -7.29 | 42 |

**Energy Minerals at -6.51% against XLE at -6.50% is a genuine independent corroboration** — two
different constructions of the same fact.

**The first design of the gate was wrong, and the evidence killed it.** The obvious gate — "no
mapped sector may differ from its proxy by more than 1.0pp" — **fails for eight of the twenty
industries above, on taxonomy alone.** TradingView's industry taxonomy is **not** GICS: a TV
industry is usually a *subset* of a GICS sector, and some large names sit in a different TV
industry than their GICS sector implies (META and GOOGL are TV "Technology Services", not
"Communications"). `Consumer Durables` is dominated by one name (TSLA, -14.97%, ~$1.44tn) inside
a 42-name industry; `Communications` is a 21-name industry whose +5.96% is APP alone (+15.75%).
Neither divergence is a data defect, and a gate that fires on them would have suppressed the whole
drill-down on every single fire.

**The gate that works is a defect detector, not an equality test.** Compare the **median absolute
delta** across the mapped industries with >=20 names, and check sign coherence:

| pull | median abs delta | industries up | verdict |
|---|---:|---:|---|
| CORRECT (Sunday, market closed) | **0.89pp** | **3 of 20** | passes |
| MIS-ANCHORED (Monday, market open) | **4.10pp** | **16 of 20** | **fails — do not publish** |

The mis-anchored pull is caught twice over: its median delta quadruples, and it claims sixteen
industries rose while the ETF table still shows only one sector up. **Fix:** §2 of the skill spec
now publishes the **SPDR ETF set as the sector table** (that is what a sector table means, and it
is what prior fires published) with the constituent aggregate as a **drill-down beneath it that
explains the move**, and the median-delta + sign-coherence gate runs on the drill-down, failing
closed.


## 3. Two degraded sources had free, better replacements

| Degraded source (2026-12-13) | Replacement | Measured result |
|---|---|---|
| CBOE index-history CSVs — HTTP 403 `AccessDenied` on every path shape | **FRED** via the bridge's `fred` pack, `fred_get_series` — **no API key required** | SP500 **7,066.17**, DJIA **48,993.88**, NASDAQCOM **23,587.96**, VIXCLS **23.25** — exact matches to the published closes |
| No independent index-history series for SPX/RUT/DJI/VIX | **FRED keyless CSV** as a second route: `fredgraph.csv?id=SP500&cosd=…&coed=…` | SP500/DJIA/NASDAQCOM/VIXCLS within **0.001** of the bridge on both Fridays |
| BLS CPI release page — `file load failed` on direct fetch | **BLS public API v2** — no key, no scrape | CPI index **336.040**, core **340.732** (Nov 2026) straight from BLS |

**Russell 2000 is the one gap that does not close.** FRED does not carry the Russell 2000 price
level — `RU2000PR`/`RUTSP` do not exist at the source, and `fred_search "Russell 2000"` returns
only `RVXCLS`, the Russell 2000 **volatility** index. `^RUT` therefore stays bridge-sourced, and
`RVXCLS` is published as its **directional** cross-check only (a vol index cannot confirm a level).
The bridge's `marketdata-app` pack also serves `^RUT`, but its `source` field reads
`"Yahoo Finance (keyless)"` — the same upstream, so it is **not** an independent source and is not
one.

## 4. The trap found on the way: the scanner's `change|1W` is anchored to the LAST close

This is not in the 2026-12-13 artifact's degraded list, because the artifact's own numbers were
correct — but it would silently corrupt a replay, and other routines pull the same column.

Measured 2026-12-14 (Monday, **market open**), the identical pull that returns Dec 4 → Dec 11 on a
Sunday returns **Dec 11 → live** on a weekday:

| ticker | scanner `change|1W` (Mon, market open) | true Dec 4 → Dec 11 week |
|---|---:|---:|
| NVDA | **+0.48%** | **−8.13%** |
| ORCL | +6.01% | −0.35% |
| MU | +5.35% | +4.08% |
| SPY | +0.69% | −3.13% |

The column is anchored to the scanner's **reference close**, which is the most recent close — it is
not a fixed calendar week. **On the 2026-12-13 Sunday fire the market was closed, so the anchor was
correct and every published weekly figure was right** (all 45 names matched the bridge exactly).
But a replay of this routine on a weekday would publish wrong numbers with every internal check
passing.

**Fix:** the skill spec's new `## Known source realities` section states the anchor rule, §2 makes
the pull conditional on a closed market, and a new **Hard rule** requires every weekly % to be
computed from two explicit Friday closes. The reconciliation in §2 is what catches a mis-anchored
pull, which is why it is mandatory rather than advisory.

**This is a candidate for a fleet-level note in `cloud-prompts/_shared/PROMPT-BLOCKS.md`** —
several routines pull `change|1W` — but that file is shared by 21 routines and this review did not
touch it. Flagged here for a separate decision.

## 5. A smaller one: the Nasdaq dividend API dates are MM/DD/YYYY

The 2026-12-13 sweep of all 24 universe names returned only two ex-dates because the date filter
was written for `YYYY-MM-DD` against an API that returns `MM/DD/YYYY`. Two names' ex-dates
(`GOOGL` Dec 7, `WMT` Dec 11) were found only because they were also the ones a human expected.
**Fix:** §10 of the skill spec now names the format.

---

## What was NOT changed

- **The deployed cron #22 prompt** was not touched, and needs no change: the skill spec is fetched
  at run time, so these fixes land on the next fire with no `cron_update` and no byte drift.
- **No published artifact was edited.** The 2026-12-13 brief's prices, weekly percentages and
  index levels were all correct; only its `## Source health` watchlist line was false and its
  watchlist section was missing. The corrected brief is republished by the next fire, not edited
  in place.
- **`cloud-prompts/_shared/PROMPT-BLOCKS.md`** was not touched — see §4. The `change|1W` anchor
  rule affects other routines and deserves a fleet-wide decision, not a unilateral edit from one
  routine's review.

## Evidence to re-check

Every claim above is reproducible against the sources named. The three that matter most:

1. `curl -s "https://raw.githubusercontent.com/karizaco/minimax-cloud-outputs/main/refs/watchlist.yaml"`
   → **HTTP 200** with 8 tickers (the watchlist exists).
2. `python3 tv_scan.py pull --body <type=sector body>` → `totalCount: 0`, while a no-filter probe
   shows the only types in `/america/scan` are `stock`, `fund` and `dr`.
3. `python3 tv_scan.py pull --names NVDA --columns "name,close,change|1W"` → the `1W` figure
   changes with the session state, matching the table in §4.

Companion artifact for the 2026-12-13 fire:
`weekly/2026-12-13-preview.md` in `karizaco/minimax-cloud-outputs`.
