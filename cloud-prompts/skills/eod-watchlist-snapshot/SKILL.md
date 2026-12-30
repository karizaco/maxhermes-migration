---
name: EOD market snapshot (CSV, full universe)
description: >-
  Save a daily CSV of OHLCV + change% + market cap for the entire US-listed
  universe and 16 international markets (AU, JP, TW, CA, EU-DE/FR/IT/ES/NL/BE/AT/PT/IE/FI/DK/GR),
  after the US close. Feeds shibui-finance for ad-hoc historical queries and
  gives you a backtest-friendly archive. Two crons: US 16:00 ET (shibui SQL),
  international 16:30 ET (TradingView stock_prices + Yahoo + helper).
---

> **Policy change 2026-09-22** — the watchlist is no longer the universe.
> This skill now pulls the full US + international universe. The 12-name
> `research/watchlist.yaml` is reserved for personal trade tracking and is
> NOT used as a market-data universe anywhere in this workflow.

> **Compute-optimization pass 2026-09-22** — three compute levers added
> (enrichment cache, holiday skip, movers-default Tue-Fri). Yahoo call cost
> remains ~800/day with default cache TTLs; raising `volume` TTL to 5+ days
> cuts Yahoo calls by ~80% (see "Cache TTL tuning" below).

## Scheduled-run conversation title (FIRST ACTION)

If this session was started by a scheduled cron run — the first message begins with
`# Cloud Mavis cron:` — set this conversation's title before doing anything else. Every scheduled
run gets its own conversation; it is never appended to an earlier run's conversation.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] <NN>-<routine name>`. Take `<NN>` and `<routine name>` from the
   first line of that cron prompt (`# Cloud Mavis cron: <routine name> (cron #NN)`).
   Example: `[31-10] 12-cross-asset-correlation-snapshot`.
3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

If this session was NOT started by a scheduled cron run, ignore this section.

# EOD market snapshot (CSV)

Produces per-day CSVs covering the **full US-listed universe** plus **16 international markets** (EU/ASX/JP/TW/CA), written the moment each market's cash close settles.

## Two crons (do not merge — different timing)

| Cron ID | Schedule | Markets | Source |
|---|---|---|---|
| `0a87adbe-1f83-4c7c-9253-38a6aaf985aa` | `30 16 * * 1-5` ET | US (4935 rows, same-day) | `shibui-finance` SQL |
| `5edfb4aa-f234-47de-b528-a686b700b0af` | `35 16 * * 1-5` ET | EU/ASX/JP/TW/CA (16 regions) | `tradingview-advanced` + `yahoo-finance` via `run_intl_cron.py` |

Manual trigger: user asks "snapshot today" or "save today's EOD" — invoke the matching cron logic.

## Output

- US: `C:\Users\admin\.minimax\projects\coding-shared\research\historical_eod\YYYY-MM-DD.csv`
- International: `…\historical_eod\<region>\YYYY-MM-DD.csv` where `<region>` ∈ `au, jp, tw, ca, eu-de, eu-fr, eu-it, eu-es, eu-nl, eu-be, eu-at, eu-pt, eu-ie, eu-fi, eu-dk, eu-gr`
- Audit lines to `research\logs\audit.log`
- Side-effect caches:
  - `research\universe_cache\<region>\meta.json` + `tickers.json` (ticker universe, 7-day TTL)
  - `research\enrichment_cache\cache.json` (per-ticker volume/pe/sector, 1d/30d/30d TTL)

## Schema (CSV header)

```
date,ticker,name,open,high,low,close,volume,change_pct,market_cap,pe_ratio,sector,currency,exchange,cap_source_symbol,share_class,us_listing,price_conflict
```

Numeric columns formatted to 4 sig figs; empty cell if data missing (don't write `"N/A"`).

For non-top-N tickers, `volume` / `pe_ratio` / `sector` may be blank (TradingView screener strips them). The enrichment cache fills them in for the top-N per region (default 500).

The last four columns are the **provenance columns**, and they are what make a cap, a listing and
a price auditable after the fact. Every row carries all four; an empty cell means "no conflict"
or "no US listing", never "unknown":

| column | value | meaning |
|---|---|---|
| `cap_source_symbol` | the ticker of the line the cap was taken from | the issuer's **primary** line — see the market-cap carrier contract below. Equals the row's own `ticker` when the row IS the primary line. |
| `share_class` | `common` / `preferred` / `unit` / `other` | the line's class. `common` is the issuer's primary line. |
| `us_listing` | `NYSE` / `NASDAQ` / `ADR` / `OTC` / `none` | whether a US trader can reach this issuer, and how. |
| `price_conflict` | `official=… source=… third_party=… delta=…` | non-empty ONLY when the venue's official print differed from the third-party quote and the official price was published. |

**The header grew from 14 columns to 18 in this revision, and a consumer that reads by position
breaks.** State the column count in `## Method` whenever it differs from the previous session,
the same way the units contract requires for a unit change.

## Units, floors and the market-cap contract (READ BEFORE WRITING ANY CSV)

**`market_cap` is written in USD. `open`/`high`/`low`/`close` stay in the listing currency**, and
the `currency` column says which. This is a hard rule: the same column has been written two ways
in this archive, and a consumer cannot tell from the file which one it is holding.

- **TradingView's `market_cap_basic` is in the LISTING CURRENCY, not USD.** Verified 2026-11-03:
  a server-side filter of `market_cap_basic > 300000000` on the Japan endpoint still returns names
  whose market cap is ¥385m — the field is compared as a JPY number, so a "¥300m" floor keeps
  essentially every listed Japanese company. Share-count reconciliation settles the unit directly:
  `market_cap_basic / close` returns the issuer's real share count for SAP (1.1626bn), Toyota
  (11.900bn), TSMC (25.770bn) and Genmab (59.11m) — all in local currency.
- **So the per-region USD floors CANNOT be handed to the screener as server-side filters.**
  `scripts/screener_filters.py` describes the field as USD; that comment is wrong. Convert first,
  then filter locally:

      usd_cap = market_cap_basic * FX[listing_currency]
      keep the row iff usd_cap >= floor_usd[region]   (and volume >= min_volume, where the region has one)

  `screener_filters.usd_floor_for_region(region)` returns the `(floor_usd, min_volume)` pair.
  Treat `filters_for_region()` as a filter over the **local-currency** number, never as the USD floor.
- **THE CONVERSION DIRECTION IS NOT OPTIONAL — read the unit of your FX table.** The formula above
  multiplies by `FX[listing_currency]`, which is only correct when `FX` is **USD per one unit of the
  listing currency**. Every FX table this fleet actually fetches is the OTHER kind — **local units
  per 1 USD** (Frankfurter and open.er-api both publish `JPY 158.25`, `TWD 32.77`, `EUR 0.8876`,
  `CAD 1.3935` per USD) — and with those tables the conversion is a **DIVISION**:

      usd_cap = market_cap_basic / FX_per_USD[listing_currency]

  **Multiplying by a local-per-USD rate is a silent 100–200x error that still produces a
  plausible-looking file.** Measured 2026-11-04 (cron #05): multiplying by 158.4 instead of
  dividing made Japan write **3,756 rows instead of 1,380** and left the $300M floor binding on
  almost nothing, while every other region came out 3–8x too fat. The archive comparison against
  the previous session's file is what caught it (the correct run lands within ~1–3% of the prior
  day's per-region row counts; the multiplied run lands 3x over). **Settle the direction before you
  write anything:** `market_cap_local / close` must return the issuer's real share count, and one
  row must satisfy `usd_cap * FX_per_USD == market_cap_local`. If your FX table is labelled "per
  1 USD", divide.
- **The floors, in USD, applied AFTER conversion:**

  | region | floor (USD) | extra volume gate |
  |---|---|---|
  | `au` | $300M | ≥ 100,000 |
  | `jp` | $300M | — |
  | `tw` | $200M | — |
  | `ca` | $200M | — |
  | `eu-de` | $300M | ≥ 50,000 |
  | `eu-fr` `eu-it` `eu-es` `eu-nl` `eu-be` `eu-at` | $100M | — |
  | `eu-ie` | $200M | — |
  | `eu-fi` `eu-dk` | $100M | — |
  | `eu-pt` `eu-gr` | $50M | — |

- **A row whose market cap the source does not report is EXCLUDED, not written blank.** A row with
  no cap cannot be tested against a floor, so writing it puts an unscreenable row in a screened
  file. Publish the excluded count per region in the Coverage table.
- **Every excluded row carries a `reason` from this closed set, and the Coverage table counts
  them per reason.** A reader must be able to tell "no market cap at all" from "below the
  floor" from "a carry-over" from "a stale venue print" — the 2026-11-03 run excluded 243
  no-cap rows into `_excluded.json` and, without a reason column, none of that was legible.

  | reason | meaning |
  |---|---|
  | `no_market_cap` | the source reports no market cap for the row |
  | `below_cap_floor` | the row has a cap, but below the region's USD floor — these are the names published under `## Below the gate` |
  | `below_volume` | the row has a cap but fails the region's volume gate |
  | `issuer_unresolved` | the row's cap could not be resolved to a primary listing line |
  | `cap_issuer_mismatch` | a carried cap failed the same-issuer assertion — the group was dropped |
  | `stale_venue_print` | the row's print is not this session's (off-official venue row) |

  The Coverage table publishes the per-reason counts for every region, and `_excluded.json`
  carries the same reasons on every row. A row with an empty or unknown reason is a defect in
  the build, not a row to publish.
- **Never change the unit of this column silently.** If a run writes it differently from the
  previous session, say so in the artifact and in `## Source health`, and restate the earlier
  session. A series that switches unit mid-stream reads as a market event that never happened.
- **Check any change to this contract with a share-count reconciliation**, not with a length or a
  spot check: `market_cap_basic / close` must land on the issuer's real share count.

## The market-cap carrier contract (READ BEFORE WRITING ANY CSV)

**The cap belongs to the ISSUER, and the source's cap is denominated in the currency of the
LINE that carries it — not in one currency for the whole issuer.** That single fact is the
carrier defect, and it is live in the archive.

Measured 2026-11-04 against the TradingView per-country scanner — one issuer, three lines:

| line | class | `market_cap_basic` | `currency` | published `market_cap` (USD) |
|---|---|---|---|---|
| `TSX:ENB` | common | 155,521,863,830 | CAD | $111.1bn |
| `TSX:ENB.PR.B` | preferred | 155,521,863,830 | CAD | $111.1bn |
| `TSX:ENB.PF.V` | preferred, **quoted in USD** | 155,521,884,141 | **USD** | **$155.5bn** |

One issuer, one company-level cap, the same integer — but because the third line trades in USD,
converting it with its OWN currency leaves it at $155.5bn while the common line converts to
$111.1bn. **The same issuer then carries two "USD" caps that differ by 1.4x**, the preferred
line clears the cap floor because of it, and a preferred outranks the common line on a
company-level cap. Seventeen Enbridge preferred lines are affected in the 2026-11-04 Canada file
alone, and the two numbers are both "USD" in the CSV, so a consumer cannot tell they disagree.

**So the cap is resolved to the issuer's PRIMARY line, converted ONCE, and every line of that
issuer carries that one USD figure.** The rule, in four parts:

1. **Resolve the primary line.** Group the region's rows into issuers with the company key the
   venue-collapse rule already uses (`(description, ticker root)`; German rows dedupe by company
   description). The primary line is the group's `common` line — the one whose ticker carries no
   share-class suffix and whose description carries no preferred/unit marker. **A group with no
   `common` line has no primary**: its cap cannot be resolved to a primary listing, so its names
   are DROPPED from the cap-filtered table and recorded in `_excluded.json` with reason
   `issuer_unresolved`. They are never published with a borrowed cap.

**Which common line is the primary, when the issuer has several.** A root group can hold more than
one `common` line - Bombardier has `TSX:BBD.A` and `TSX:BBD.B`, Canadian Tire has `TSX:CTC` and
`TSX:CTC.A`, and a trust can hold `TSX:DHT.U` and `TSX:DHT.UN`. The primary is the line whose
`market_cap_basic` carries the source's OWN per-line cap: the source computes that number as
`close x share count` for one line per instrument, so it arrives with a **fractional part**, while
every sibling line of the same issuer carries the company-level integer cap. Measured 2026-11-16 on
the Canada file, that signature picks the carrier on all 14 root groups with more than one common
line - `TSX:BBD.B`, `TSX:CCL.B`, `TSX:CSW.A`, `TSX:CTC.A`, `TSX:FFH.U`, `TSX:QBR.B`, `TSX:RCI.B`,
`TSX:SGR.U`, `TSX:TCL.A`, `TSX:TECK.B`, `TSX:TPX.A`, `TSX:URB.A`, `TSX:DHT.U` - and it is the only
rule that survives the three cases a volume tie-break gets wrong (`TSX:DHT.U` 200 shares against
`TSX:DHT.UN` 23,807; `TSX:FFH.U` 0 shares against `TSX:FFH` 49,304; `TSX:SGR.U` 22,735 against
`TSX:SGR.UN` 123,436). Where no common line carries a fractional cap, the most liquid common line
is the primary. **The issuer group is keyed on the VENUE as well as the ticker root** (`(venue,
root)`): a carried cap must resolve to the same issuer *and* the same venue, because the
verification in `scripts/intl_assert.py` compares the venue-qualified ticker root - a cap carried
across venues is a hard failure, and a group whose common line sits on another venue is excluded as
`issuer_unresolved` rather than published with a borrowed cap.
2. **Carry the cap, and record the carry.** Every row publishes `cap_source_symbol`: the ticker
   of the line whose `market_cap_basic` the published USD cap was taken from. For the primary
   line it is the row's own ticker; for every other line of the issuer it is the primary's
   ticker. **The conversion is applied ONCE, to the primary's `market_cap_basic`, using the
   PRIMARY's currency** — never to each line's own number.
   **Order matters: resolve the issuer groups and assign the primary's cap BEFORE the floor is
   applied.** A group then either survives the floor entirely or is excluded entirely, so a
   published row never points at a `cap_source_symbol` that is not in the file — and a preferred
   line of a below-floor issuer is below the floor too, instead of inheriting a cap its own
   issuer never earned.
3. **Assert the carry is issuer-preserving.** For every row whose `cap_source_symbol` differs
   from its own ticker, the two symbols MUST resolve to the same issuer group. This is a
   build-time assertion, not a note: a mismatch means a cap was carried across issuers, so the
   group is dropped and recorded with reason `cap_issuer_mismatch`. A carried cap whose issuer
   cannot be resolved is never published.
4. **Flag the non-common lines, and never let one outrank the common line.** `share_class` is
   `common` / `preferred` / `unit` / `other`, derived from the ticker suffix and the description
   — **NOT from the scanner's `type` column, which reads `stock` for common AND preferred lines
   alike** (verified 2026-11-05: `TSX:ENB` and `TSX:ENB.PR.B` both return `type=stock`; only
   the US scanner's `dr` distinguishes a depositary receipt). A preferred line carries the
   issuer's company-level cap, so **in any cap-ranked table the issuer's `common` line sorts
   ABOVE it, always** — a preferred never wins on a borrowed cap. Where a cap-ranked table would
   otherwise be led by a non-common line, publish the common line instead and list the
   preferred lines beneath it, flagged.

### The cross-venue cap check — the ADR line is a second opinion on a cap

The issuer's US line is an independent reading of the same company-level cap, and it is cheap:
`POST https://scanner.tradingview.com/america/scan` with `symbols.query.types = ["stock","dr"]`
returns **13,376** rows, of which **737** are `type=dr` depositary receipts, and the OTC lines
(`OTC:BCMXY`, `OTC:MURGY`, …) come back with them.

**Pull that universe in ONE call and ASSERT it — do not page it.** `range` is a PAGE SIZE (it
caps at 6,000 per call), and the scanner's default page order is **not stable between two
requests**, so a paged pull **overlaps and misses names** while looking healthy: measured
2026-11-06 (cron #17), a 9-page offset pull returned 13,500 rows containing only 8,689 unique
symbols; measured 2026-11-12, an unsorted two-slice pull returned 20,155 rows whose union held
20,001. The completeness check is a **SET test**, not a row count: `totalCount == rows returned`
is **necessary and not sufficient**.

```bash
python3 - <<'PY'
import json, urllib.request
URL = "https://scanner.tradingview.com/america/scan"
COLS = ["name", "close", "market_cap_basic", "exchange", "type"]
body = {"symbols": {"query": {"types": ["stock", "dr"]}}, "columns": COLS,
        "sort": {"sortBy": "name", "sortOrder": "asc"}, "range": [0, 20000]}
req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json",
                                      "User-Agent": "Mozilla/5.0"})
p = json.loads(urllib.request.urlopen(req, timeout=45).read())
rows = p.get("data") or []; total = p.get("totalCount")
# The row key is the BARE ticker (`d[0]`); `s` is VENUE-PREFIXED (`NYSE:BW`, `OTC:BCMXY`).
names = {r["d"][0] for r in rows if r.get("d")}
if total is not None and len(names) != total:
    raise SystemExit(f"TRUNCATED PULL: {len(names)} distinct names against totalCount {total}"
                     f" - a FAILED pull; do not publish a short universe")
json.dump({"totalCount": total, "rows": rows}, open("/workspace/_us_universe.json", "w"))
print("universe:", len(names), "of totalCount", total)
PY
```

A pull that fails the assert is a **FAILED pull**: report it, do not publish it.

**Where an issuer has a US ADR line, compare the two caps after conversion. They must agree
within 10%.** A disagreement is a cap finding: publish the primary line's cap, record the
delta, and flag the row.

This check is what settles the BHP question, and it is why the check exists. On 2026-11-04
`ASX:BHP` published $199,978,375,677 (A$286.81bn ÷ 1.434205) and the ADR line `NYSE:BHP` reads
$199,731,606,351 — **agreement within 0.12%** — and `market_cap_basic / close` returns ≈5.16bn
shares on both, which is BHP Group Ltd's ordinary share count. The implied count is also stable
across all eight archived sessions (5.08–5.16bn). **The 2026-11-03 run's note that "BHP's cap
still reads ~$202bn vs a real ~$86bn" is a bad lookup in that run's notes, not a defect in the
data** — nothing in the archive supports $86bn, and two independent venues agree the cap is
~$200bn.

Publish that finding the way the check publishes anything else: as a number with a source and a
delta. A run asserting a cap is 2.3x wrong with no second source behind it is how a wrong
number survives for eight sessions, so **a cap claim without a cross-venue or share-count
second reading is not publishable.**

The ADR line is ALSO the source for `us_listing` (below) — it is a per-issuer second reading of
the cap and a per-issuer US listing, in one pull.

### `us_listing` — which of these a US trader can actually reach

Every published row carries `us_listing`: `NYSE` | `NASDAQ` | `ADR` | `OTC` | `none`.

- `ADR` — the issuer has a US line that is a depositary receipt (the America scanner's `type` is
  `dr`). This is the normal case for a foreign issuer.
- `NYSE` / `NASDAQ` — the issuer has its own US listing on that exchange, not a depositary
  receipt.
- `OTC` — the US line is an OTC quotation (`OTC:` prefixed).
- `none` — no US listing.

**Do not source this from `us-eod/{date}.csv`.** That file is shibui's `country_iso='US'`
universe and it does NOT contain the ADRs: on 2026-11-04 `BHP`, `RIO`, `SAP` and `TSM` are all
absent from it, because shibui's US universe carries only 10 ADR lines out of ~5,000 rows. The
America scanner is the source — one pull, three calls, and it returns the OTC lines too.

**Match on the issuer, not on the ticker.** The America scanner describes the US line as "BHP
Group Ltd Sponsored American Depositary Receipt Repr 2 Shs" against the AU line's "BHP Group
Ltd", so strip the depositary/class suffix and compare the issuer name. A name that matches no
US line is `none`.

**The issuer key must be built on punctuation-CLEAN tokens, or the matcher matches nothing
(2026-11-19).** The America scanner appends " Ltd." **with a trailing period**, and a key built
by dropping the corporate-form words from the end of the token list does not strip it: "Ltd." is
not "ltd", so the key comes out `accorsaltd` and never matches the local `accor`. Measured on the
2026-11-19 fire, **186 issuers that DO have a US line were published as `none`** - Accor, Ampol,
Asics, Air Water, ASX Limited, Amotiv - and the archive had carried that false absence for every
session. **So: strip the trailing period from every token before the form-word pop, split the
token list on ALL punctuation (not only on spaces and dots), and hold the minimum key length at 2,
not 3** - the shorter key is the correct one ("T&D Holdings, Inc." -> `td`, "M3, Inc." -> `m3`,
"Sumitomo Pharma Co.Ltd." -> `sumitomopharma`).

**And the matcher must not pair two DIFFERENT companies that share a name.** The same fire's
twelve `us_listing` losses were all corrections of false matches - `Aegean Airlines SA` was paired
with `Aegon Ltd`, `Challenger Limited` with `Challenger Gold`, `Endeavour Group` with `Endeavour
Silver`, `Perpetual Limited` with `Perpetuals.com`, `Banco Santander, S.A.` with `Banco
Santander - Chile`, `Capital B` with `Capital Bancorp`, `Iren S.p.A.` with `IREN Limited`,
`Mitsubishi Corporation` with `Mitsubishi Chemical`, `Sumitomo Corporation` with `Sumitomo
Chemical`, `Black Diamond Group` with `Black Diamond Therapeutics`, `Integral Group` with
`Integra LifeSciences`. **The America scanner's `country` column is the issuer's home country on
a foreign line** (`NYSE:BHP` -> Australia, `NYSE:SA` -> Canada, `OTC:DEUZF` -> Germany) and is a
far stronger discriminator than the name - but a country guard on its own is too strict: measured
on 2026-11-19 it published ~50 false negatives (Canada Goose, Wienerberger, UniCredit and a dozen
genuinely ADR-listed Japanese names came out `none`). **The next step is a country guard paired
with an issuer-token-subset guard** (the US line's distinctive tokens must be a subset of the
local line's, so "Endeavour Silver Corporation" fails against "Endeavour Group Ltd"); until both
are in place, the false pairs are disclosed in the report's caveats rather than silently
published.

## The venue-collapse rule — the PRIMARY venue's line wins, and the change field must reconcile (2026-11-13)

**The collapse picks the issuer's PRIMARY listing venue's line, not the busiest venue's.**
Measured 2026-11-13: picking the busiest venue published `NEO:QBR.A` (Quebecor Class A, Cboe
Canada) at C$74 with a **+105.56%** change, while the primary `TSX:QBR.A` closed at C$80,
+2.83%. The NEO line's own arithmetic (`close - close/(1 + change/100) = change_abs`, i.e. 38 off
a C$74 close) implies a prior close of **C$36** — a price Quebecor did not trade at for months.
The line's change field was stale and the stock never moved 105% that day. A file that looked
perfect carried a fabricated move.

**The test that catches it.** A line's **implied prior close** — `close / (1 + change/100)` —
must reconcile with the **prior session's close for the same instrument**. The lookup key is the
**symbol including its share-class suffix** (`BCE.PR.B`, not `BCE`), taken from the primary
venue's line where the symbol was quoted on several venues. If the two differ by more than 5%,
the line's print is not this session's: it is a `stale_venue_print`, and the issuer's primary
venue line is published instead.

**The corrected collapse order.**
1. Primary venue first, then a reported cap, then volume, then cap — the busiest venue is not
   the authoritative venue. Per region: au ASX; jp TSE, NAG, FSE, SAPSE; tw TWSE, TPEX; ca TSX,
   TSXV, CSE, NEO; eu-de XETR, FWB, LSX, LS, GETTEX, DUS, MUN, SWB, TRADEGATE, HAM, HAN; the
   single-venue regions keep their venue.
2. Drop a line whose implied prior does not reconcile with the prior session's close, and count
   it in the manifest's `off_official_rows` — it is the SAME unique instrument as the published
   line, so it is NOT an `_excluded.json` row (that would break
   `unique_instruments == written + sum(excluded)`).
3. If EVERY line of a group is off-session, exclude the group once with reason
   `stale_venue_print`.

**Two traps on the way.**
- **The prior-close lookup is per SYMBOL, not per issuer root.** Comparing a preferred line's
  implied prior with the COMMON line's prior close flags every Canadian preferred as stale —
  measured 2026-11-13: 183 false exclusions, and the Canadian file fell from 621 to 475 written
  rows against a prior session of 631. `TSX:BCE.PR.B` is compared with `TSX:BCE.PR.B`.
- **A carried-over close is NOT a stale print.** A row whose close EQUALS the prior close is a
  carry-over (disclosed in `_carryover.json`), even when its change field is a leftover; the
  implied-prior test applies only to rows whose close has MOVED.

## The venue-official price rule — the exchange's own print wins

**Where an exchange's own official auction/close price is available and differs from the
third-party quote, the official price IS the price.** The third-party number is not averaged,
not hedged, and not left as a prose note in `## Caveats` — it is published beside the official
one, in the row, with the delta.

Measured 2026-11-03, Vienna: AT&S (`VIE:ATS`) closed €138.00 (+5.67%) on the scanner while the
Vienna official auction printed €139.60 (+6.89%) — and every other checked close on that session
matched its official price to the cent. Measured 2026-11-03, Athens: the ATHEX official close was
2,616.12 (euro2day, 17:25) while TradingEconomics' CFD read 2,617.5 — a 1.4-point difference.
Both sat in the 11-03 report as prose notes, which is exactly how a price conflict survives into
the archive as an unflagged row.

**The rule, in three parts:**

1. **Prefer the venue's own auction/close.** The official close is the number the market settled
   on; a CFD, a broker quote or a scanner's last trade is a derivative of it. Publish the
   official close in `close` and `change_pct`, and derive `change_pct` from the official close
   against the same session's prior close.
2. **Publish the conflict, in the row.** A row whose close was resolved to an official price
   carries `price_conflict`: `official=<price> source=<where> third_party=<price>
   delta=<abs> (<pct>)`. A row with no conflict carries an EMPTY `price_conflict` cell — never
   `"N/A"`.
3. **The same rule applies to the index row.** The `## Market context` index table publishes the
   official index close with its SESSION DATE and source; where a CFD differs, the delta is
   published there too, not only in the caveats.

**What counts as venue-official:** the exchange's own end-of-day auction print (the exchange's
site or its licensed data feed), the local press wire that reports the official close, and the
index provider's own closing level. **A CFD is NOT venue-official** — it is a third-party quote
of an index, it trades continuously, and it can and does print a different level at the same
instant. Where the only available quote for an index is a CFD (there is no Yahoo index symbol for
the ATHEX), the official close comes from the press and the CFD is the third-party value recorded
in `price_conflict`.

**Where no official price can be obtained, the third-party close stands and the row carries no
`price_conflict`** — an unverified conflict is not a conflict. Say which one it was in
`## Source health`.

## The contract-adjustment artefact — the change field can be measured against an unadjusted price basis (2026-11-16)

**A capital repayment with a share consolidation makes the source's `change` field meaningless, and
the implied-prior test does NOT catch it.** Measured 2026-11-16 (cron #05): `TWSE:3714` (Ennostar)
returned **+54.14%** on its first day back from a trading suspension - TAIFEX contract adjustment
56-2026 suspended the stock from 5 to 13 November for a **NT$4.579508488 capital repayment and share
consolidation**, effective 16 November, with 1,084.0983 ex-right shares per contract. The stock
closed at NT$87.40 against a pre-adjustment NT$56.70: a real fall of about **16%**, published as a
**+54% gain**. The source's own arithmetic still reconciles (the implied prior equals the unadjusted
prior close), so the stale-print test passes it and the row looks clean.

**So a large move is checked for a corporate action before it is published as a move.**
1. A `|change|` above ~20% with an `open` far above the prior close, or a trading suspension
   ending on the session, is a contract-adjustment candidate - not a move.
2. The exchange's own contract-adjustment notice (TAIFEX, the exchange's corporate-action feed) names
   the suspension window and the adjustment; the effective price is the adjusted close and the real
   move is measured against the ADJUSTED prior base.
3. Such a row stays in the CSV with the source's own field (the archive's convention) and is
   **excluded from the mover tables and from the headline**, with the artefact disclosed in the
   report's caveats. A fabricated +54% in a mover table is worse than a missing row.
4. The `open` column is the tell: on 2026-11-16 `TWSE:3714` opened at NT$101 against a NT$87.40
   close, a range that no session on the adjusted basis could produce.

**A second instance, and the clearest one yet: `ASX:CMW` (Cromwell Property Group) returned
+422.86% on its first session after a 5-FOR-1 CONSOLIDATION of its stapled securities** (approved
at the AGM on 17 November 2026 with 99.71% of votes cast, effective 17 November; pre-consolidation
securities last traded on 18 November and post-consolidation trading opened on a deferred
settlement basis on 19 November; securities on issue go from 2,618,866,699 to 523,773,340). The
source computed its own `change` on the SAME unadjusted basis, so the implied prior equals the
unadjusted prior close and **the stale-print test passes it** - the row looks clean to every
reconciliation. The `open` column is the tell again: A$1.74 open against an A$1.83 close on a row
whose prior close was A$0.35. On the adjusted basis (A$0.35 x 5 = A$1.75) the real move is about
**+4.6%**. The row stays in the CSV with the source's own field and is excluded from every
published table, with the artefact disclosed in the caveats.

## The close of record — a SETTLEMENT STAMP is not a PRICE (2026-11-05)

**Never publish a close that has not been checked against an independent reading.** A vendor's
close field can carry the stamp *"Closed at <date> 4:00 PM ET"* and still hold a **pre-auction
print** — on 2026-11-05 the exchange's `/info` `secondaryData.lastSalePrice` read AAPL
345.1551 / MSFT 537.705 / NVDA 182.29 against true closes of **344.17 / 535.93 / 181.60**
(+0.29% / +0.33% / +0.38%), for every name checked, while still stamping the cell as the
close. The 2026-11-04 file had taken the same field and been right — so the field is not
trustworthy *in general*, only on the sessions where it is checked.

**The close of record is the consolidated 16:00 ET auction print.** Two cheap checks:

1. **The Yahoo regular-session final bar** — `chart/{SYM}?interval=1m&range=1d` (NO
   `includePrePost`) ends with a synthetic bar whose `O=H=L=C` and volume is 0; that single
   price IS the official close. The daily bar's close agrees with it.
2. **An independent quote service** — CNBC/CTA (`quote.cnbc.com/quote-html-webservice/…`)
   stamps `last_time` at exactly `16:00:00-05:00` and matched 36/41 sampled closes exactly on
   2026-11-05 (the misses: 4 penny names under 0.1%, and one preferred where CNBC resolved the
   COMMON line because of its own symbol form).

**The tell:** if the vendor's close is ABOVE the last minute's traded price by more than a tick
on a session that fell into the close, the vendor is serving a pre-auction snapshot. Report the
disagreement count; publish one number.

**Also settle the session with a bar-timestamp test, never a hardcoded offset:** the daily bar
is settled when its timestamp is at or after the 16:00 ET close **for that date's UTC offset**
(`ts >= 21:00Z` on an EST date, `>= 20:00Z` on an EDT date). On 2026-11-05, 993 of 4,896
symbols were still serving the PRIOR session's bar at 17:00 ET and 288 more settled on a later
pass — **re-sweep the unsettled rows** rather than publishing the prior session.

**Class-share symbol maps are per vendor, and a plain-base fallback publishes another
security's price.** `ABR-P-D` → Yahoo `ABR-PD`, Nasdaq `ABR^D`; `USB-P-H` → Nasdaq `USB^H`.
Never fall back to the plain base (`LEN-B` → `LEN` is the Class A COMMON line).

**shibui's `LIMIT/OFFSET` pagination needs a unique `ORDER BY`** (`ORDER BY symbol`), or pages
overlap and rows go missing; **keyset pagination** (`WHERE symbol > :last ORDER BY symbol LIMIT
200`, sequential) is the safe form — concurrency makes shibui throttle.

**The numeric formatter must be regression-tested every run:** re-format every numeric string
of the PREVIOUS published file and compare byte-for-byte (35,802/35,802 exact on 2026-11-05).
US rule: 4 significant figures with trailing zeros stripped, **except values >= 100000, which
keep full precision**; `volume` and `market_cap` integers; `change_pct` / `pe_ratio` 4 sig figs.
A plain `%.4g` renders 830500 as `8.305e+05`.

The full run log for 2026-11-05 is in `docs/IMPROVEMENTS-cron20-eod-watchlist.md`.

## Steps — US universe (cron `0a87adbe…`)

1. Paginate `mcp__shibui-finance__stock_data_query` 25 times: `LIMIT 200 OFFSET 0, 200, …, 4800`, filter `country_iso='US'`, join `stock_quotes` for OHLCV on the target date, join `valuation` (market_cap) and `fundamentals_derived_daily` (trailing_pe).
2. Run `C:\Users\admin\AppData\Local\Temp\assemble_eod_csv.py` (or equivalent) to read all 24 externalized artifacts + 1 inline batch, dedupe by first-prefix, parse JSON, write CSV.
3. Append audit: `eod_snapshot target=historical_eod:YYYY-MM-DD rows=4935 source=shibui_sql_universe_corrected_overwrite`.

**Why shibui, not TradingView, for US?** The international TradingView screener response strips `volume` / `pe_ratio` / `sector`. The shibui JOIN schema (`stock_quotes` + `valuation` + `fundamentals_derived_daily`) gives the full CSV row in one query. Swapping US to TradingView would lose three columns.

---

# The US fact table — schema v2, derived columns, quality flags (2026-11-06)

**The US file is the fleet's shared end-of-day fact table.** Before this revision it was a
data dump: a session snapshot with 14 columns, and every downstream routine re-derived
relative volume, the moving averages, the ATR and the gap on its own, from whatever it
happened to have. Two routines then disagreed about what "relative volume" meant, and a
consumer could not tell an empty cell from a failed fetch.

**This section is the contract for the US file.** It is fetched at RUN time, so an edit here
lands with the next fire and needs no prompt redeploy.

## 1. The schema — 32 columns, the first 14 unchanged

```
date,ticker,name,open,high,low,close,volume,change_pct,market_cap,pe_ratio,sector,currency,exchange,
rel_volume,pct_from_52w_high,pct_from_52w_low,sma_20,sma_50,sma_200,pct_vs_sma_50,pct_vs_sma_200,
atr_14,atr_pct,gap_pct,avg_daily_dollar_volume,float_shares,market_cap_usd,cap_source_symbol,data_quality,
settle_status,settle_round
```

- **The first 14 columns are the original session columns, in the original order.** A
  consumer that reads by position keeps working; the new columns are appended.
- **State the column count in `## Method` whenever it differs from the previous session** —
  the archive now holds 14-column, 30-column and 32-column files, and a consumer must be able
  to tell them apart without parsing the header.
- **`settle_status` and `settle_round` are the row's own statement of how its close was
  settled** (added 2026-11-12, `EOD_SETTLE_V1`). `settle_status` is a closed vocabulary:
  `CONFIRMED` (the published close was matched by an INDEPENDENT reading of the venue's
  auction print), `UNCONFIRMED` (a close is published but no independent reading was
  available for that line), `NO_BAR` (no session bar and no venue print — no close is
  published). `settle_round` is the probe round in which the row's close last changed
  (`0` = it never moved after the first pull). The cell is never empty.
- The numeric rule is unchanged: 4 significant figures with the fractional trailing zeros
  stripped, except values ≥ 100000 which keep full precision; `volume`, `market_cap`,
  `market_cap_usd`, `avg_daily_dollar_volume` and `float_shares` are integers.
  **Regression-test the formatter every run**: re-format every numeric string of the
  PREVIOUS published file and compare byte-for-byte.

## 2. The derived columns — computed ONCE, here

Every routine in this fleet used to re-derive these. Now the routine derives them once,
from ONE price-history pull, and every consumer reads the same number. The definitions are
the contract:

| column | definition |
|---|---|
| `rel_volume` | session volume ÷ mean volume of the **30 sessions before** the session |
| `avg_daily_dollar_volume` | mean(`close` × `volume`) over those same 30 prior sessions |
| `sma_20` / `sma_50` / `sma_200` | mean close over the last 20 / 50 / 200 bars **ending at** the session bar |
| `pct_vs_sma_50` / `pct_vs_sma_200` | (`close` ÷ `sma` − 1) × 100 |
| `atr_14` | mean true range over the last 14 bars ending at the session bar; TR = max(h−l, \|h−prev_close\|, \|l−prev_close\|) |
| `atr_pct` | `atr_14` ÷ `close` × 100 — the stop-distance measure |
| `pct_from_52w_high` / `pct_from_52w_low` | (`close` − the 252-bar high/low) ÷ that extreme × 100 |
| `gap_pct` | (published `open` − prior close) ÷ prior close × 100 |
| `float_shares` | the vendor's public float (`ownership_stats.shares_float`) |
| `market_cap_usd` | equal to `market_cap` on this file — see the currency rule below |

**One history pull serves both the session and the derived columns.** Ask the daily-bar
feed for a YEAR of daily bars, not one day: the session bar is the last bar, and the
moving averages, the ATR, the 52-week extremes and the 30-session averages all come out
of the same response. A second pull is a second chance to disagree with itself.

**The price history is split-adjusted**, so the averages and the extremes sit on the same
basis as the session close. A reverse split inside the window is not a data error.

**The index proxies and the sector ETFs are NOT in the equity universe.** The vendor's
`country_iso='US'` universe carries equities, not ETFs, so `SPY`, `QQQ`, `IWM`, `DIA`, `RSP`
and the eleven sector ETFs have to be pulled as their own symbol list. Without them the
Market read loses its index table and the sector table loses its ETF column — which is
exactly the comparison that tells a reader whether the average move and the cap-weighted
move disagree.

**Class-share symbol forms are per vendor, and the plain base is never a fallback**
(`LEN-B` → `LEN` would publish the Class A COMMON line's price under the Class B ticker):
`ABR-P-E` → Yahoo `ABR-PE`, `USB-P-H` → `USB-PH`, `BRK-A` → `BRK-A`.

## 2b. The close, the prior close, and the settle (2026-11-06)

**THE DAILY BAR'S CLOSE IS STILL DRIFTING FOR THE FIRST ~10 MINUTES AFTER THE CLOSE.**
Measured 2026-11-06: a history pull at 16:01 ET and a second at 16:10 ET differed on **150 of
4,775 session closes**, while the session VOLUME was already unchanged between the two passes
(median ratio 1.0000). **The close keeps moving after the volume has settled**, so a single
pull at 16:0x publishes 150 closes that are not the official close. **Pull the history TWICE
and let the LATER pass win the session bar** (the merge keeps the earlier bars from either
pass). The bar's own close and its synthetic final bar agree once it settles; the vendor's
`/info` stamp is not the test (see the 2026-11-05 note).

**A ROW WITH NO SESSION BAR GETS EMPTY PRICE CELLS — AND "NO BAR" IS NOT ALWAYS "DID NOT
TRADE".** On 2026-11-06, 117 rows had no session bar: 43 last traded on an earlier session,
and **70 had a sub-second CTA closing print** (a handful of shares) that the daily-bar feed
does not publish and that Yahoo's own quote service timestamps to an EARLIER session. For
those rows the two sources disagree on the price AND on whether a print occurred, so **no
close is published** — check them against CNBC/CTA and publish the count.

### `change_pct` — the PRICE change, on ONE consistent basis

**`change_pct` is the session's price change against the prior session's close, and the price
change is the archive's convention** — 2026-11-02 … 2026-11-05 all published it. A change %
that cannot be reconciled with the ARCHIVE'S OWN record — the prior session's published close —
is not a change %, because a consumer joining two files would compute a different number.

Three candidates for the anchor, and two things break the obvious one. Measured on the
2026-11-06 fire: **233 of 4,892 rows** published a change that was not the session's price
change (median error 0.46pp, max **5.2pp**).

| candidate | what it is | when it is wrong |
|---|---|---|
| **the prior session's published close** | the archive's own record — the default anchor | it is the RAW print, so it is not comparable across a reverse split (CDT: 0.0423 → 1.31 reads **+2997%** for a session that moved +54.85%) |
| the quote service's `previous_close` | split- **and** dividend-adjusted | on an ex-distribution date it sits BELOW the price basis (AB: 34.02 against 34.90, which published a −2.32% session as **+0.26%**) |
| the bar series' prior close | split-adjusted, from the same history pull | its feed may not have processed a split yet (CDT's prior bar is the raw 0.0423), and a bar whose DATE was never asserted is a STALE bar — "the previous bar" can be two sessions back, which is how ARL published +9.10% for a +3.90% session |

**So the anchor is resolved in this order, and the row is told which case it is:**

1. **the prior session's published close**;
2. a quote prior close **more than 5% above** it → a **reverse split** intervened: the
   published prior close is a raw pre-split print, so the quote's split-adjusted prior close
   becomes the anchor and the row is flagged **`SPLIT_ADJUSTED`**;
3. a quote prior close **more than 0.5% below** it → **either** an **ex-distribution**: the
   quote is dividend-adjusted, so **the PRICE change stands** on the published basis and the
   row is flagged **`EX_DISTRIBUTION`**; **or** a **defective published prior close**, which
   is a different fact and needs a different answer — see the rule below;
4. no published prior close → the bar series' prior close, **with its date asserted**;
5. no anchor at all → `NO_PRIOR_CLOSE`.

### A GAP BELOW THE PUBLISHED PRIOR CLOSE IS NOT ALWAYS A DISTRIBUTION (2026-11-23)

**Measured on the 2026-11-23 fire: the prior session's published close was WRONG for 279 rows,
and the rule above mislabelled every one of them as a distribution — which hid the session's
biggest mover from the movers table.** The archive's 2026-11-20 file published NVDA's close as
**128.10**; the exchange's own historical record (`api.nasdaq.com/api/quote/NVDA/historical`)
says **125.53**, which is also what the vendor's price history and the quote service both
carried. NVDA's real move that session was **+31.48%**, not the **+28.88%** the archive's
number produced — and because the gap was read as a distribution, the row was flagged
`EX_DISTRIBUTION` and **excluded from the movers table and from the headline**.

The adjudication was per-row, against the exchange's record: of the 279 rows whose published
prior close disagreed with the corroborated close, **279 of 279** were confirmed by Nasdaq's
own historical close — **zero** of them were distributions.

**So the two cases need to be told apart, and the discriminator needs NO new source.** The
quote service's prior close is dividend- **and** split-adjusted; the bar series' prior close
is split-adjusted **only**. When the two **agree** (within 0.5%), **no distribution can be in
play** — a dividend would make them differ — so the gap against the published prior close
cannot be a distribution: it is the **published prior close that is the outlier**.

⇒ **The corroborated prior close becomes the anchor** (the bar series' prior close, with its
date asserted), and the row is flagged **`PRIOR_CLOSE_SUPERSEDED`**. The flag says, per row,
that the prior session's file cannot reproduce this row's change % — which is true, because
the prior session's file is wrong on that row.

- The rule is **derived, not assumed**: it needs only `--quote-prev` and the price history,
  both of which the run already has.
- **The prior session's file still has to be repaired.** Today's artifact names the affected
  count and the rows; it does not silently rewrite the prior session's published file (that is
  a separate, deliberately-published repair).
- A superseded row is **NOT** an ex-distribution row: it is a real move, so it **stays in the
  movers table** and it is **not** excluded from the headline.

`gap_pct` uses the same anchor, so a gap and a change are never measured against different
sessions. The checker asserts the result against the prior session's file (`--prior-csv`), so
the artifact is gated on it. A value that disagrees with the recomputed one by more than
0.05pp is **replaced**; a value that agrees is left byte-for-byte alone. **`--quote-prev` is
required**: without the quote service's prior close, a split cannot be told from a move.

### The ex-distribution rows — the price change is not a market move, and the row says so

**On an ex-distribution date the price change is a mechanical artefact, and a reader's screen
shows a DIFFERENT number.** SITC went ex a $3.00 special distribution on 2026-11-06: the price
change is **−81.29%** (3.57 → 0.6678) and the screen's dividend-adjusted basis reads
**+17.2%** (0.57 → 0.6678). **37 of 4,775 rows have a prior close that differs by more than 2%
between the two bases.** The file publishes the PRICE change — the archive's convention, and
the one a reader can reconcile against the published closes — and the row is flagged
`EX_DISTRIBUTION` so the divergence is visible.

**So the file publishes the PRICE change (the archive's convention, verifiable from the two
published closes) and FLAGS the affected rows `EX_DISTRIBUTION`** — the flag is set when the
quote service's dividend-adjusted prior close sits more than 0.5% below the prior session's
published close (`--quote-prev`, the batched `v7/finance/quote` response). The count and the
worst rows are published in the artifact's `## Method & caveats`, so the divergence is named
rather than silent. A reader who wants the screen's basis can see, per row, that the two
differ.

**The DERIVED columns (`gap_pct`, `pct_from_52w_high/low`, the moving averages) stay on the
split-adjusted series the contract defines** — the history is SPLIT-adjusted but **not**
dividend-adjusted — so on a distribution date they inherit the artefact, and the caveat must
say so, because `change_pct` and `gap_pct` are then on different bases.

**`rel_volume` is computed from the SAME history pull**, never from a vendor average-volume
field: the 2026-11-06 fire left `rel_volume` on a vendor average denominator, which mixes
sources with the session volume and disagrees with the moving averages by up to ~13% on the
liquid names (AAPL 0.8827 vs 0.9926). **This file's `rel_volume` IS the fleet's definition** —
a routine that needs a relative volume reads this column, not its own vendor average.

## 2c. The BASE assembly owns the numeric format, and the settle window is longer than 10 minutes (2026-11-09)

**THE DERIVE STAGE DOES NOT REFORMAT THE BASE SESSION FIELDS.** `eod_derive.py` copies
`open` / `high` / `low` / `close` / `volume` / `pe_ratio` / `market_cap` **verbatim** and only
formats what it computes (`change_pct`, the derived columns, `market_cap`). So the numeric rule
— 4 significant figures, trailing zeros stripped, values ≥ 100000 at full precision, integers
for volume/cap/float — **must be applied by the base assembly**, before the derive stage runs.
Measured 2026-11-09: a base that handed over raw floats published `close = 1.2400000095367432`
and **every other assertion still passed (28/28)** — the format was not asserted anywhere.
`tools/check_eod_artifact.py` now asserts it (101,066 numeric cells on that session), and the
range must be widened **in formatted space** so the published close can never sit outside the
published high/low after rounding.

**THE SETTLE WINDOW IS LONGER THAN 10 MINUTES, AND THE QUOTE SERVICE'S PRICE IS NOT THE
AUCTION CLOSE.** On 2026-11-09 the first history pass (16:21–16:27 ET) was still drifting: a
second pass (16:31–16:39 ET) changed the close on **2,001 of 4,775** session bars. Two
independent readings settle it:

| name | 1st pass close | 2nd pass close | 1-minute final bar (O=H=L=C, vol 0) | quote service |
|---|---|---|---|---|
| AAPL | 350.69 | 350.69 | 350.69 | 350.69 |
| AGL | 114.055 | 114.02 | **114.02** | 113.87 |
| AP | 5.96 | 6.00 | **6.00** | 5.955 |
| ALG | 140.48 | 140.97 | **140.97** | 140.74 |

**The second pass and the 1-minute final bar agree (48/48 sampled names); the quote service's
`regularMarketPrice` disagrees on 3 of those 4** — it is a last-trade quote, not the 16:00 ET
auction print. So: **keep the LATER history pass and cross-check against the 1-minute final
bar — not against the quote price.** The quote service remains the source for the market cap,
the trailing P/E and the dividend-adjusted prior close, which is what `--quote-prev` needs.

**CORRECTED 2026-11-11 — the close comes from the VENUE'S SETTLED PRINT, not the vendor's
daily bar.** "Take the close from the settled daily bar" above holds for LIQUID names and is
WRONG for thin ones, where the bar holds a **pre-auction print**:

- The archive's own `us-eod/2026-11-10.csv` carries HAIN's 11-10 close as **0.135** — which is
  **Nasdaq's consolidated record** (`/historical`) — while **Yahoo's daily bar for that same
  session says 0.14**. The archive is on the venue's basis; the vendor's bar is the outlier.
- On 2026-11-11 the venue's settled print (`api.nasdaq.com/api/quote/{SYM}/info` →
  `secondaryData.lastSalePrice`, stamped "Closed at 4:00 PM ET") and Yahoo's settled daily
  bar agree within 0.01% on **2,652 of 4,774** rows, within 0.1% on **3,847**, and differ by
  **0.5% or more on 314 rows (14 above 5%)** — MDBH 1.51 vs 1.7195, TVGN 5.47 vs 6.00,
  VRM 6.45 vs 6.99. Yahoo's bar holds a pre-auction print on those names.
- **CNBC/CTA corroborates the venue**: its `last`, when stamped `16:00:00-05:00`, equals the
  venue's print on every sampled name with a material gap (TVGN 5.47, VRM 6.45, HFBL 22.76,
  MDBH 1.51). CNBC's `last` is the last trade **including the extended session**, so it is the
  close only when it is stamped exactly 16:00:00 — the ETFs came back stamped 16:10/16:15,
  i.e. after-hours prints.
- **Yahoo's 1-minute synthetic final bar is NOT the close on thin names**: it is `O=H=L=C`
  with volume 0, but on those names it carries the session's HIGH or LOW (TVGN 6.00 = the
  day's high), not the close. It agrees with the published close on 3,847 of 4,762 names —
  a cross-check, not a price source.

**So: the US file's close is the venue's settled print**, with the vendor's daily bar as the
cross-check and as the SERIES for the derived columns. A row whose session bar the vendor
does not publish still gets the venue's close (72 rows on 2026-11-11); a row with no print
anywhere keeps empty price cells (45 rows) rather than a borrowed price. The derived columns
are computed from the vendor's series with the session bar's close REPLACED by the venue's
print, so one row carries one price.

**And the vendor's own EOD tables lag the session.** `shibui` carried no `2026-11-09` row in
`stock_quotes` (its latest was `2026-11-06`), so the session prices cannot come from the
vendor — they come from the **venue's settled print**, while the vendor supplies the
universe, the carrier caps, the floats and the GICS sectors.

### THE VENUE'S SETTLED BLOCK, NOT ITS LIVE BLOCK (2026-11-12)

The venue's `/info` endpoint carries **two** price blocks, and reading the wrong one is a
silent wrong-close:

| block | stamp | what it is |
|---|---|---|
| `secondaryData.lastSalePrice` | **"Closed at \<date\> 4:00 PM ET"** | the official 16:00 ET **auction print** — the close of record |
| `primaryData.lastSalePrice` | "Nov 12, 2026 5:26 PM ET" | the **LIVE** print — after the close it carries an **extended-hours** trade |

Measured 2026-11-12 on a pull made at 18:15 ET: AAPL primary `$354.79` @ 5:26 PM ET against
secondary `$354.88` @ "Closed at 4:00 PM ET"; JPM `$342.80` vs `$342.98`; WMT `$125.8152` vs
`$126.19`. **Yahoo's 1-minute FINAL bar corroborates the SECONDARY print** (AAPL 354.88), which
is what proves the secondary block is the auction close and the primary block is the tape.

Two measured consequences of reading the live block as the close:

- the published close was an **after-hours price** — and an after-hours price sits OUTSIDE the
  session's own range, so **817 rows** needed the venue's day range under the live print against
  **384** under the settled print;
- the **settle probe loop measured the after-hours tape moving** instead of the close settling,
  so it never went quiet and hit its 12-round cap with **122 symbols still "changed"** at
  17:08 ET (1,199 symbols changed over the 12 rounds). The probe's "drift" was an artifact of
  the source, not of the feed.

So: **the settled block is the close of record; the live block is the tape.** The primary print
is used only when a symbol serves no settled print AND its primary stamp is still inside the
regular session (a stamp after 16:00 ET is an extended-hours print, not a close). The probe
loop measures the same settled block, so its drift measurement is a drift measurement again.
Both scripts (`fetch_eod_venue.py`, `fetch_eod_settled.py`) implement this.

### THE EXCHANGE'S CONSOLIDATED TABLE IS THE AUTHORITY - NOT THE /info BLOCK (2026-12-04)

**The venue's /info settled print is NOT the exchange's closing price, and on thin names it
is not even close to it.** Measured on the 2026-12-03 session: the archive published
Innventure's close as **0.2636** (Nasdaq's own /info secondaryData, stamped "Closed at
Dec 3, 2026 4:00 PM ET") while **Nasdaq's own consolidated historical table says 0.275** -
the move was **+440.3%**, not the **+417.9%** the file published.

| measurement (2026-12-03) | value |
|---|---|
| rows whose published close changed | **3,189 of 4,869** |
| of those, moved by >0.5% / >5% | **619 / 11** |
| worst corrections | AGXI 46.07 -> 36.13 (-21.6%), ESLA 0.322 -> 0.355 (+10.2%), DGICB 31.30 -> 34.30 (+9.6%), INTS 2.72 -> 2.50 (-8.1%) |
| rows whose published VOLUME changed | **4,268**, median **+1.78%** (the vendor's daily bar UNDERSTATES the consolidated volume; worst -75.5%) |
| liquid names | unchanged (AAPL -0.01%, NVDA -0.05%, ABBV 0.00%) |

**The adjudication is unambiguous.** On all ten of the largest divergences the **vendor's own
daily bar agreed with the consolidated table** and the /info print was the outlier - so the
defect is in the /info block, not in the price series. The consolidated table
(api.nasdaq.com/api/quote/{SYM}/historical) is the exchange's OFFICIAL closing-price and
volume record, and it is the same adjudicator the archive already uses for the prior-session
anchor (the 2026-11-23 NVDA repair).

**So the close of record is now the consolidated row, and /info is the fallback.** The
venue's /info print stays the source for a symbol the consolidated table does not serve
(388 of 4,887 on the 2026-12-03 pull - OTC lines and preferred classes).

**TWO ENDPOINT TRAPS.** (1) The historical endpoint rejects a **single-day** date range:
fromdate=todate=2026-12-03 returns **NO rows** for every symbol (4,887 calls, 0 hits) - use a
**7-day window** and pick the session's row out of it. (2) The volume field prints **"N/A"**
on ~10% of the rows; that is a missing value, not a zero - keep the close and leave the volume
empty.

**What the correction does to the artifact.** The confirmation pass is re-run against the
corrected closes, and the settle evidence tightens sharply: on the 2026-12-03 session the
rows CONFIRMED against an independent reading went from **2,448 to 4,582**, UNCONFIRMED from
**2,317 to 280**, and the rows with no close at all from **104 to 7**. The base assembly's
venue_vs_bar_diff counter reads **0** - one row carries one price.

**The failure mode this replaces.** A published close that no exchange record reproduces is
worse than a missing one: the consumer cannot tell which number is wrong, and the mover
table leads with it. When the two venue endpoints disagree, the CONSOLIDATED table wins and
the disagreement is published, not smoothed.

**The index proxies and the sector ETFs are pulled as their OWN symbol list** — the vendor's
`country_iso='US'` universe carries equities, not ETFs, so `SPY`, `QQQ`, `IWM`, `DIA`, `RSP` and
the eleven sector ETFs are added to the history pull (`fetch_eod_settled.py` → `PROXY_SYMBOLS`).
Without them the report's Market read has **no index table** and every sector-ETF column reads
`n/a` (measured 2026-11-12).

### WHEN THE VENUE IS UNREACHABLE - the bridge's market-recap feed is the universe-wide corroboration (2026-12-21)

**The Nasdaq public API can be unreachable from the cron egress for a whole session, and on
2026-12-21 it was.** Measured: a single request to api.nasdaq.com returns an HTTP/2 stream
INTERNAL_ERROR and the HTTP/1.1 retry times out at 25 s with 0 bytes (the DNS name resolves).
All three Nasdaq paths were affected at once: the venue sweep (0/4,865 settled prints in
328 s), the targeted day-range pass (0 rows) and the exchange's own consolidated historical
table (0/4,865 records in 940 s - an OUTAGE, not a missing session row). A direct probe of
AAPL/INV/EVRL over a 7-day window timed out on every read.

**So the run ships on the vendor's settled daily bar - and the venue's absence must be
corroborated at UNIVERSE scale, not on a 44-name sample.** The bridge's market-recap
get_quotes carries exactly that: the session close with an as_of settlement stamp
(21:00Z on a 16:00 ET close), the official session volume, and an agreement check against
CNBC's own tape inside the bridge.

- **THE PACK CAPS AT 40 SYMBOLS PER CALL** - pass 200 and the response says "requested: 40".
  **122 calls cover a 4,865-name universe** and take ~75 s (one Pipeworx quota unit per call,
  not per symbol - the byo tier is 200 calls/day, and the whole pull is 122 of them). Batch 40,
  sleep ~0.15 s between calls, checkpoint to disk every 20 calls.
- **The settlement test is the stamp, not the price**: keep only the rows whose as_of falls
  on the session date (on 2026-12-21, 4,506 of 4,536 resolved names were stamped 21:00-21:03Z;
  26 carried an EARLIER session's stamp - those are carry-over rows and are not this session's
  close). market_state reads "post".
- **329 of the 4,865 names do not resolve** - almost all of them preferred classes
  (ABR-P-D, ACP-P-A, AGM-P-F, ...): the tape the bridge carries does not serve preferred
  lines. That is a source property, not a pull failure.
- **MEASURED AGAINST THE PUBLISHED CLOSE (2026-12-21)**: of the 4,505 published rows it could
  be compared on, **4,474 agree within 0.05%, 31 within 0.5% and NONE differ by more than
  0.5%** (worst 0.29%) - so the vendor's daily bar is corroborated at universe scale by an
  independent, settlement-stamped tape. On the VOLUME the two agree to a median of 0.00%, but
  **109 rows differ by more than 5%** and the bar prints MORE than the tape on all but one of
  them (worst TRTX 6,683,648 vs 1,405,257, +375.6%) - so rel_volume on those rows is
  measured against a session volume the tape does not show.
- **The bridge's own cross-check is a second, independent verdict**: 4,439 agrees, 69
  disagrees, 25 not_comparable, 3 unavailable. Publish it.

**What this does NOT change.** The close column stays the vendor's settled daily bar: the
market-recap feed is a third-party tape, not the exchange's own record, so it CORROBORATES and
does not adjudicate. The Coverage table's close basis must name the vendor's bar and say what
corroborated it, and the Source health table must carry the venue's failure in full.

**The index proxies are the one place where the bridge's dividend-adjusted prior close and the
archive's own published prior close disagree - and the disagreement is a fact, not an error:**
SPY, IWM and DIA match EXACTLY, while **QQQ (-0.174%) and RSP (-0.375%) went ex a distribution
between the sessions**, so their published PRICE change understates the tape (QQQ raw +0.01% vs
dividend-adjusted +0.19%; RSP raw -0.12% vs +0.26%). Publish that in the Market read's
caveats.

**A BYPRODUCT worth keeping.** The bridge's proxy read is the only fresh cross-read of the
index and sector ETFs when the vendor's universe has no ETFs in it (SPY/QQQ/IWM/DIA/RSP plus
the 11 sector ETFs come from the price history, not the equity universe).

## 2d. The SETTLE LOOP — detect the feed's quiet instead of sleeping a fixed time (2026-11-12)

**THE WALL IS A DATA-LATENCY WALL, AND IT IS MEASURED IN DRIFT, NOT IN MISSING BARS.**
A symbol's session bar can EXIST and still be PROVISIONAL: the venue's print and the
vendor's bar both keep moving after the close, per symbol, asynchronously.

| measurement | result |
|---|---|
| 2026-11-10, a 16:05 ET pull vs a 16:42 ET pull | **1,531 of 4,794 session closes moved (31.9%)**, the largest by 8.45% |
| 2026-11-11, a 16:15 ET pull vs a 16:47 ET pull | **142 of the 443 names that already had a session bar at 16:15 still moved (32.1%)** — BGMS -5.62%, APUS +4.89%, CRD-B -3.06% |
| the drift rate across the whole 16:05→16:11 window | **FLAT at 29–35%** — pulling later inside that window bought nothing |
| the LIQUID core at 16:12 ET | already final (the daily bar matched the 1-minute final bar on 39/40) |
| the universe at 16:15 ET | 90.4% of a 490-name sample carried the session bar; the rest kept moving until ~16:45 |

**So the wall is a THIN-NAME wall, and a fixed sleep is a guess.** The routine therefore
**detects** the quiet instead of sleeping 40 minutes:

```bash
python3 /workspace/eod_scripts/fetch_eod_settled.py --symbols <symbols.csv> \
    --session <YYYY-MM-DD> --out /workspace/work/history.jsonl \
    --settle-map /workspace/work/settle_map.json \
    --probe-size 300 --probe-interval 240 --max-rounds 12
```

- **PASS 1** is the whole universe, one year of daily bars (`range=1y`) — the derived
  columns and the 30-session denominators all come out of it, and the session bar is its
  last bar.
- **THE PROBE LOOP** pulls a **stratified sample** every `--probe-interval` seconds: half
  from the **LOWEST-liquidity names** (the thin names are where the drift and the big
  relative moves live) and half at random, plus every symbol that moved in an earlier
  round or still has no bar. The probe measures **two** things per symbol — the vendor's
  session bar (`range=5d`: 1.6 KB against 24.1 KB for a year) **and the venue's settled
  print**, which is the thing that gets published. A round is quiet only when BOTH are
  unchanged.
- **INVARIANT:** every symbol that ever changed is re-pulled every round until it stops
  changing, so the published close is the latest value the feed ever showed.
- The loop exits when a round is quiet AND the residue re-pull is quiet. `--max-rounds`
  bounds the wait; the residue is then published as it stands and the artifact says so.

**THE PROBE'S DETECTOR IS BATCHED, AND THE VENUE POLLS ON ITS OWN CADENCE (2026-11-16).**

Measured on the 2026-11-13 fire: the probe loop put **~11,951 requests** on the wire (5,593
vendor bars + 5,593 venue prints + 765 duplicate chart re-pulls) over 12 rounds, against a
Yahoo egress measured at 8.8 req/s and a Nasdaq endpoint measured taking **777 s on its
second pass instead of 255 s** — the loop was throttling the very source the next stage
depends on. Three changes, **none of which touches what is published**:

- **THE DETECTOR IS BATCHED.** Yahoo's `v7/finance/spark` carries **up to 20 symbols in ONE
  request** (measured 2026-11-16: 20/20 resolved, 10 back-to-back 20-symbol calls in 1.45 s
  ≈ 138 symbols/second). The probe now detects movement with ~24 requests per round instead
  of ~466. The spark close is **ROUNDED** (2-3 dp) and carries no volume/open/high/low, so
  it is a **detector value only**: the movement tolerance is `max(0.005, |close| x 0.0002)`
  and the rounding error is ~1e-5, three orders of magnitude inside it. **Any symbol the
  probe decides MOVED is re-read from the per-symbol chart**, which carries the full bar and
  the full-precision close - the same bytes as before. A symbol spark cannot resolve falls
  back to the per-symbol chart, so the detector is never blind for any name.
- **THE VENUE POLLS ON ITS OWN CADENCE.** The venue's settled print is a **stamped** auction
  print; the vendor's daily bar is a series that keeps ingesting - the two do not settle at
  the same time. The venue is polled **every round while it is still MOVING** and backs off
  to **every other round** once it has been quiet for two consecutive polls; any venue
  movement snaps it straight back to every round. The cadence is set by the EVIDENCE, not by
  a guess - and the run now **reports `bar_moved` and `venue_moved` separately per round**,
  so the next session's data can set the cadence from measurement.
- **THE PROBE SET SHRINKS.** The old residue was the set of symbols that had **ever**
  changed, so it grew monotonically (765 names by the last round on 2026-11-13) and every
  round re-pulled names that had been quiet for hours. It is now the set of symbols that are
  **still moving** - a symbol that moved is re-measured until it stops moving and then
  LEAVES. The invariant is unchanged: **every symbol that ever changed is re-pulled until it
  stops changing.**

The exit test is unchanged in strength and explicit about the venue: **a round can only be
called quiet when the venue was measured in it**, and the quiet streak counts consecutive
quiet **venue polls** - a round that skipped the venue neither advances nor resets it, so two
quiet polls 8 minutes apart still count as two.

**The probe loop has its own contract test**, `tools/test_eod_settle_probe_contract.py`
(15 cases): it drives the REAL `main()` against a SYNTHETIC feed - no network, no clock, no
sleep - and asserts the invariants above, including the one that matters most: **a rounded
spark close is not a movement**. Five fault injections (the venue value not stored on a
move, the cadence never backing off, the spark fallback dropped, a skipped round advancing
the quiet streak, the ever-changed residue restored) are each observed to FAIL it.

## The HALF-DAY session — the close is at 1:00 PM ET, and `rel_volume` is depressed for every name (2026-11-27)

**A session can be SHORTER than 6.5 hours, and every clause above that says "16:00 ET" is
then a false statement about the close of record.** Measured on the 2026-11-27 fire (the
Friday after Thanksgiving — the US market closes at **1:00 PM ET**):

- the venue's settled stamp reads **"Closed at Nov 27, 2026 1:00 PM ET"** on **4,799 of the
  4,800** settled prints it served. The venue stamps the EARLY close correctly, so the
  settled block is still the close of record and nothing about the close rule changes.
- the settle probe went quiet after **2 rounds** rather than the usual ~12, because the feed
  had been settling since 1:00 PM ET — three hours before the 16:00 ET fire. A short session
  is a FASTER run, not a weaker one.
- **`rel_volume` is depressed for EVERY name, by the session length.** `rel_volume` is the
  session's volume against the mean volume of the prior 30 **FULL** sessions, so a 3.5-hour
  session divides into a 6.5-hour denominator: the median `rel_volume` was **0.39** on
  2026-11-27 against **0.84** on the prior full session (46% of it). A name reading below
  1.0 is **not illiquid** — it traded a normal amount for the hours the market was open.
  **So the report must publish this caveat**, or a reader comparing two files reads the
  session-length effect as a liquidity event. The report builder derives it: it compares the
  median `rel_volume` in the file against the prior session's and states the ratio when it
  falls below 85%.
- the report's close wording is a **parameter**, not a constant: `build_eod_report.py` takes
  `--close-label`, and the run passes the session's actual close time ("1:00 PM ET (EARLY
  CLOSE - half session)"). The `## Coverage` basis, the settle evidence and the
  settled-vs-live paragraph all read from it, so no section claims a 16:00 ET close on a
  1:00 PM session.

**How to know a session is short: read the venue's settled stamp, not a holiday table.**
The exchange's own stamp is the authority — it says "Closed at <date> 1:00 PM ET" on a
half-day and "4:00 PM ET" on a full day. Check it on ONE liquid name at the start of the run
(`api.nasdaq.com/api/quote/AAPL/info` → `secondaryData.lastTradeTimestamp`) and pass the
label down. The half-day dates are also the day after Thanksgiving, the Christmas Eve
weekend, and the July 3rd holiday weekend, but the STAMP is what proves it.

**The INDEPENDENT CONFIRMATION — a different feed, and the measured reason the obvious
one is wrong.** The published close is the VENUE's settled print, so the independent reading
must be a source that is not the venue. Measured on 2026-11-11: the **TradingView America
scanner** (2 POST calls, ~20,350 lines, ~3 seconds) agrees with the **vendor's daily bar**
on **4,497 of 4,526** rows (99.4%) and with the **venue's print** on only **67.8%** — TV
corroborates the BAR, not the venue, so using it to confirm the published close would flag
1,450 rows where the venue is right and the bar is wrong. **It is a cross-check of the
vendor's bar, never a confirmation of the published close.**

The confirmation is therefore **Yahoo's 1-minute FINAL bar** (`O=H=L=C`, volume 0) — a
different feed, so an agreement is a real corroboration. On thin names that synthetic bar
carries the session's HIGH or LOW rather than the close, so a disagreement there is
EXPECTED: the row is published as **`UNCONFIRMED`**, never smoothed, and the counts are
published in `## Coverage`.

**CNBC/CTA is the fleet's third source but it is only usable INSIDE the session window:**
outside it, `last_time` degrades to a DATE (`"2026-11-11"`) and the "stamped exactly
16:00:00-05:00" test cannot be applied — and its `last` then carries a later print (MDBH
1.72 against the venue's 1.51).

**THE VENUE'S DAY RANGE IS WINDOW-BOUND.** The range that brackets the venue's close comes
from `GET /api/quote/{SYM}/summary` → `summaryData.TodayHighLow` ("$1.7195/$1.5100"), and
Nasdaq populates it only close to the session — **outside that window it returns `N/A` for
the illiquid names**, which are exactly the names whose close needs it (the vendor's bar
carries a pre-auction print there). So the range pass is **targeted**: it is pulled only for
the rows whose close no candidate range brackets (605 rows on 2026-11-11, ~2 minutes), and it
must run inside the window. A row whose range no source can supply publishes **empty**
high/low and is flagged `HIGH_LOW_UNAVAILABLE` — never an invented range.

**THE VENUE STAGE'S THREE PULLS RUN CONCURRENTLY (2026-11-14).** They are independent data
pulls, and run one after the other they cost **26–35 minutes** after the probe exits (the
venue's settled print 255 s — and 777 s when Nasdaq throttles — the day-range pass ~10 min,
the independent reading ~9 min). Now: the **independent reading runs concurrently with the
sweep** (it does not depend on the venue; only the comparison does), and the **day-range pass
streams** — the candidate ranges are a pre-pass over the history and the quotes, so a row's
range need is decided the moment its close arrives and the venue's own range is pulled for it
**while the sweep is still running**. Measured on the 2026-11-13 session: **the whole venue
stage costs 418 s (7.0 min)** against 26–35 min sequential, with the artifact unchanged
(34/34 assertions, and 4,823 of 4,846 closes identical to the published 2026-11-13 file).

**THE WALL CLOCK, WITH THE NUMBERS.** The publish time is dominated by the SETTLE, not by
the code: `16:00` start → `16:05` pass 1 → `~16:45` the feed's quiet (the thin tail's last
ingestion — **no source publishes the auction print earlier**) → `+4 min` the probe's second
quiet round → `+7 min` the venue stage → `+4 min` build, push and verify → **~17:00**. The
floor is the settle itself; the code removes the waste around it.

**THE CAP IS PUBLISHED ON THE SESSION'S PRICE BASIS.** The vendor's cap table lags the
session (its rows are dated T+1), so the issuer's **share count** is taken from the vendor's
carrier row and multiplied by the published close:
`implied_shares = vendor_cap / prior_close; cap = implied_shares * close`.
Where a SECOND reading (the quote service's own market cap) disagrees with the vendor's
share count by more than 25%, the second reading wins — the vendor's cap is off by orders of
magnitude for ~300 micro-caps. `market_cap / close` is therefore exactly the issuer's share
count on the published basis, which is the identity the checker asserts.

## 3. `data_quality` — a per-row flag, so a consumer can trust a row

**A row is published with empty cells and NO marker only when the marker is `OK`.** An
empty cell with no flag is the defect this column exists to remove: a consumer cannot
distinguish "not applicable" from "the fetch failed".

The vocabulary is closed. A cell may carry several flags joined with `|`, in this fixed
precedence (most severe first):

| flag | meaning |
|---|---|
| `NO_CAP` | the row's issuer cap could not be resolved — the cell is empty, **never zero** |
| `CAP_CARRIED` | the cap was resolved from another line of the same issuer — see `cap_source_symbol` |
| `HIGH_LOW_UNAVAILABLE` | high/low left empty on purpose: no range bracketed the close |
| `RANGE_ADJUSTED` | high/low came from the vendor's day range, not the daily bar |
| `NO_HISTORY` | no session bar in the price history, so no derived column exists |
| `NO_PRIOR_CLOSE` | the prior session's settled close could not be resolved, so the change % could not be verified |
| `PRIOR_CLOSE_SUPERSEDED` | the prior session's PUBLISHED close is wrong - the exchange's own record contradicts it - so the change % is measured on the corroborated prior close and the prior session's file cannot reproduce it (2026-11-23: 279 rows; NVDA 128.10 → 125.53) |
| `EX_DISTRIBUTION` | the row went ex a distribution between the sessions: the price change is a mechanical artefact, not a market move (the screen's dividend-adjusted basis differs — the count is published) |
| `SPLIT_ADJUSTED` | a split happened between the sessions: the change % is measured on the split-adjusted basis, so the two RAW published closes are not comparable (CDT, JSPR, ONCO) |
| `NO_PE` | no trailing P/E for the row |
| `NO_SECTOR` | no GICS sector for the row |
| `OK` | none of the above — and it appears only alone |

**The Coverage table publishes BOTH the populated counts and the per-flag counts.**
"Populated" alone is not a coverage statement: 4,840 populated closes out of 4,896 rows
reads as 98.8% coverage when 65 of those rows carry a range that had to be abandoned.

## 4. The market-cap carrier rule — one issuer, one cap

**The cap belongs to the ISSUER, and the carrier is the VENDOR'S OWN row** — never a
volume heuristic. The vendor stamps a company-level cap on one class row per company and
leaves the siblings null; LILA carries its cap over LILAK despite 4× the volume. Pull the
vendor's `valuation` rows, take the rows that carry a non-null cap, and that IS the carrier
map.

**Every line of that issuer publishes the issuer's cap, and every non-carrier line says
which row it came from.** `cap_source_symbol` is the carrier's ticker; it equals the row's
own ticker on the carrier row. This is the same contract the international file already
uses, and it is what makes a preferred line's cap correct: every quote service reports the
ISSUER's common-share count on a preferred line, so a per-line cap on a preferred row is
the wrong number, while the issuer's cap is right.

**The consequence must be stated in the artifact: one issuer now appears on more than one
row, so a cap-weighted aggregate MUST deduplicate on `cap_source_symbol` first.** The file
still does not support cap-weighted sector aggregates (the vendor's caps are coarse and
the sector ETFs disagree with them) — the flag makes the double count visible instead of
silent.

- The carrier map is resolved **before** the floor or any cap filter, so a published row
  never points at a `cap_source_symbol` that is not in the file.
- A cap that cannot be resolved is left **empty with `NO_CAP`**. Never zero.
- The `market_cap / close` implied share count must be plausible (order 10³–10¹³) on every
  capped row. That is the guard that catches a cap carried across issuers.

## 5. The currency rule — the `currency` column must do its job

**Every row of the US file is USD.** `market_cap` is USD, `open`/`high`/`low`/`close` are
USD, and the `currency` column says `USD` on every row.

- **Publish `market_cap_usd` explicitly.** It equals `market_cap` on this file, and a
  consumer that re-derives a USD cap must never have to guess.
- **State the conversion direction in `## Method`**: *no FX conversion is applied to this
  file*. The identity to assert downstream is `cap_usd × 1.0 == cap_local`. On the
  international file the identity is `usd_cap × FX_per_USD == market_cap_local` — a
  MULTIPLY against a local-per-USD rate, and the direction that produced cron #05's
  100–200× error on 2026-11-04.
- **The guard that catches that class of bug is cheap**: `market_cap / close` must return a
  plausible share count, and one row must satisfy the identity above. On the US file it is
  a no-op guard. Run it anyway.

## 6. The markdown skeleton (fixed order)

```
# EOD US market snapshot — <session>
## TL;DR
## Coverage
## Market read
## Top movers
## Source health
## Method & caveats
```

- **`## TL;DR` — exactly three bullets**: what the session did (with the counts), the one
  most consequential move, and the caveat that changes how to read the numbers. A fourth
  bullet is a defect.
- **`## Coverage`** — the populated count AND the basis of every column, then the
  per-flag counts of `data_quality`, then **the universe assertion** (rows pulled vs rows
  written, and the lines added/removed against the prior session — the vendor's country tag
  is NULLABLE, so a silent delta is a universe change nobody can see) and **the settle
  evidence** (how many rows are `CONFIRMED`, `UNCONFIRMED` and `NO_BAR`).
- **`## Market read`** — a **table**, never prose: the index proxies with their closes and
  changes, the advance/decline counts, and the sector table (sector, average move, median
  move, names, up, down, the sector ETF and its move). At least six numeric rows.
- **`## Top movers`** — the liquid names (volume ≥ 100,000), gainers and losers, with the
  relative volume and the ATR% so the row carries its own context. **The table's columns are
  `Ticker | Name | Close | Change | Volume | relVol | ATR % | Market cap`** (eight, the fleet's
  table budget): the relative-volume column is headed **`relVol`**, never "relative volume", and
  the **market cap** is the issuer-level USD number from the CSV's `market_cap` column,
  shortened (`$2.9M`, `$54.2M`, `$1.2B`, `$1.23T`). A row with no cap prints an EMPTY cell —
  never `$0`. The `Sector` column that used to sit there moved out of the table and stays in
  the CSV (and in the TL;DR's headline mover); the cap earned the slot, because a reader
  cannot size a mover without it.
- **`## Method & caveats`** — the column count, the market-cap currency and the conversion
  direction, the carrier rule and the dedupe warning, the `data_quality` vocabulary, every
  derived-column definition, the range rule and the never-zero rule, **the settle loop**
  (how the close was settled and confirmed) and **the cap's published basis**.

## 6b. The chat reply — the Signal list carries the market cap (2026-12-29)

**The reply's `### Signal` list is the mover list, so it carries the mover's size.** The shared
`## DELIVERY` block owns the reply's SECTION layout; this section owns the CONTENT of one
Signal line, and it is the same shape for the artifact's `## Top movers` table.

**One line per name, in this order:**

```
- RMSG +95.78% — Real Messenger Corporation, $2.9M, 623.3M shares, relVol 65.71×
```

- **the ticker**, then the session's change, then the name, then **the market cap**,
  then the volume, then the relative volume;
- **the market cap sits right after the name** — it is the issuer-level USD number the CSV's
  `market_cap` column carries (never the per-line cap, never a quote-service market cap), and
  it is SHORTENED: `$2.9M`, `$54.2M`, `$1.2B`, `$1.23T` — one decimal below $1B, two from $1T
  up, `$0` never printed (a row with no cap simply omits the cap clause, and the CSV's
  `NO_CAP` flag says why);
- **the relative volume is labelled `relVol`** — `relVol 65.71×`, never "relative volume" and
  never "rel. volume". The number is the CSV's `rel_volume` column, which this file defines;
- the volume is shortened to millions of shares (`623.3M shares`) when the exact number is
  noise, and printed in full below 1M shares.

**Order:** by absolute move, biggest first, gainers then losers, exactly as the artifact's
movers tables are ordered — the Signal list is a summary of the artifact, never a second
ranking of its own. **No catalyst clause** unless a catalyst was actually sourced, and no
"relative volume" wording anywhere in the line.

## 7. The run-time fetch — the scripts, and the marker that keeps a stale copy out

The derive stage is a **script**, not prose, so the numbers cannot drift between runs:

```bash
# --- fetch the derive-stage scripts (run-time fetch: fixes land with no redeploy) ---
# The CAPABILITY marker is mandatory: an OLDER copy of these scripts is still published
# and it would silently write the 14-column file. The contents API is authoritative and
# is NOT CDN-cached, so it is tried first.
# Each file carries its OWN marker: EOD_SETTLE_V1 for the settle-stage scripts,
# EOD_SETTLE_V2 for the BATCHED probe script (2026-11-16 - a stale copy without the
# batched detector would silently put the old request volume back on the wire),
# EOD_BASE_V1 for the base assembly, EOD_DERIVE_V3 for the derive stage (V3 = the
# PRIOR_CLOSE_SUPERSEDED anchor rule of 2026-11-23), EOD_QUOTES_V2 for the quote
# batch (2026-11-27 - a stale copy accepts the literal crumb "Too Many Requests"
# and resolves 0/4,902 quotes with no error raised), EOD_DERIVE_V4 for the report
# builder (2026-11-27 - a stale copy hardcodes a 16:00 ET close and misstates a
# HALF-DAY session, and omits the short-session `rel_volume` caveat), and
# EOD_DERIVE_V5 for the report builder's movers table (2026-12-29 - the movers table
# now carries the MARKET CAP and heads the relative volume `relVol`),
# and EOD_CONSOLIDATED_V1 for the consolidated-record scripts (2026-12-04 - the
# exchange's consolidated table supersedes the venue's /info settled print).
# builder (2026-11-27 - a stale copy hardcodes a 16:00 ET close and misstates a
# HALF-DAY session, and omits the short-session `rel_volume` caveat).
mkdir -p /workspace/eod_scripts
for SPEC in \
  "fetch_eod_universe.py:EOD_SETTLE_V1" "fetch_eod_quotes.py:EOD_QUOTES_V2" \
  "fetch_eod_settled.py:EOD_SETTLE_V2" "fetch_eod_venue.py:EOD_SETTLE_V1" \
  "fetch_eod_consolidated.py:EOD_CONSOLIDATED_V1" "patch_eod_consolidated.py:EOD_CONSOLIDATED_V1" \
  "build_eod_base.py:EOD_BASE_V1" "patch_eod_session_closes.py:EOD_BASE_V1" \
  "eod_derive.py:EOD_DERIVE_V3" "build_eod_report.py:EOD_DERIVE_V5" ; do
  F=${SPEC%%:*}; MARK=${SPEC##*:}
  S=/workspace/eod_scripts/$F
  for U in \
    "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/skills/eod-watchlist-snapshot/scripts/$F?ref=main" \
    "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/skills/eod-watchlist-snapshot/scripts/$F" \
    "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/skills/eod-watchlist-snapshot/scripts/$F" ; do
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$S.tmp" "$U" 2>/dev/null
    if [ -s "$S.tmp" ] && grep -q "$MARK" "$S.tmp" 2>/dev/null; then
      mv -f "$S.tmp" "$S"; break
    fi
    rm -f "$S.tmp"
  done
  if [ ! -s "$S" ] || ! grep -q "$MARK" "$S" 2>/dev/null; then
    echo "eod-derive: UNAVAILABLE ($F has no version carrying the $MARK marker)"
    echo "no derived columns; no push"
    exit 1
  fi
done
```

**A missing script is a FAILURE, not a degraded run.** Publishing the old 14-column file
after the fleet has started reading `rel_volume` and `data_quality` is worse than
publishing nothing: the consumer cannot tell which shape it is holding.

**The GATE is fetched at run time too.** `tools/check_eod_artifact.py` lives in the repo,
and the cron sandbox's cwd is **not** a repo checkout — so it is never run from
`tools/check_eod_artifact.py`. It is downloaded over the same three-URL ladder and
demanded by its capability marker `CHECKER_VERSION: eod-artifact-2026-11-23.1`: the CDNs cache `main`
independently, so a copy without that marker is a stale gate that checks fewer rules. If no
copy carries it, the run stops — it does not publish an ungated artifact.

Then, in order:

```bash
# 0. the US universe + the vendor's carrier rows, public floats, trailing P/E and GICS
#    sector - ONE joined keyset sweep (~25 bridge calls instead of ~66; the bridge is
#    metered per CALL, not per row)
python3 /workspace/eod_scripts/fetch_eod_universe.py /workspace/work/vendor_sweep.jsonl \
    /workspace/work/vendor_refs.json

# 1. the quote batch: the dividend/split-adjusted prior close (--quote-prev), the trailing
#    P/E, and the market cap used as the SECOND reading on the issuer's share count
#    >>> THE RESOLVED COUNT IS A HARD ASSERTION. Measured on the 2026-11-27 fire: the
#    >>> published script's handshake accepted the literal crumb "Too Many Requests" (17
#    >>> characters, under its 40-character test) as VALID, sent every query to that host,
#    >>> and got `{"error":{"code":"Unauthorized"}}` on all 4,902 - while the run printed
#    >>> `quotes=0/4902` and RAISED NO ERROR. The quote source was silently absent for the
#    >>> whole universe: no adjusted prior close (so a split cannot be told from a move),
#    >>> no trailing P/E, no second market-cap reading. The crumb is now validated by
#    >>> PROBING the quote endpoint with it, and the host list rotates on a mid-run refusal.
#    >>> **A resolved count of 0 (or a large shortfall) is a FAILED quote source, not a
#    >>> quiet one** - the run must not proceed as if it had one. Check the count and the
#    >>> `ok` line before stage 2.
python3 /workspace/eod_scripts/fetch_eod_quotes.py /workspace/work/symbols.csv \
    /workspace/work/quote_batch.json

# 2. the price history + THE SETTLE PROBE LOOP. Pass 1 is the whole universe (a year of
#    daily bars serves the session AND the derived columns); the loop then probes until
#    the feed stops moving, and writes the settle map (the temporal evidence).
python3 /workspace/eod_scripts/fetch_eod_settled.py --symbols /workspace/work/symbols.csv \
    --session <YYYY-MM-DD> --out /workspace/work/history.jsonl \
    --settle-map /workspace/work/settle_map.json \
    --probe-size 300 --probe-interval 240 --max-rounds 12

# 3. the venue's settled print (THE CLOSE OF RECORD) + the venue's day range (targeted) +
#    the independent confirmation - the settle map is updated in place.
#    The three pulls run CONCURRENTLY (measured 2026-11-14: the stage costs 7.0 min instead
#    of 26-35) - the independent reading does not depend on the venue, and the day-range
#    need is decided per row as the sweep streams.
python3 /workspace/eod_scripts/fetch_eod_venue.py --symbols /workspace/work/symbols.csv \
    --out /workspace/work/venue_info.json --settle-map /workspace/work/settle_map.json \
    --history /workspace/work/history.jsonl --quotes /workspace/work/quote_batch.json \
    --session <YYYY-MM-DD> --threads 96

# 3b. put the venue's print into the session bar, so ONE row carries ONE price
python3 /workspace/eod_scripts/patch_eod_session_closes.py \
    /workspace/work/history.jsonl /workspace/work/venue_info.json \
    /workspace/work/history_patched.jsonl <YYYY-MM-DD>

# 3c. THE EXCHANGE'S CONSOLIDATED RECORD IS THE AUTHORITY for the close and the volume.
#     The venue's /info settled print disagrees with it on thin names (measured 2026-12-03:
#     INV 0.2636 vs 0.275). Pull the consolidated table, patch it into BOTH the session bar
#     and the venue close, and re-run the independent confirmation against the corrected
#     closes - the settle evidence tightens from 2,448 CONFIRMED to 4,582 on that session.
#     FAIL SOFT: if the pull is unavailable, CONTINUE with the venue print and say so in
#     ## Source health. A missing source is never a reason to publish nothing.
#     >>> THE CONSOLIDATED TABLE'S PUBLICATION IS NOT GUARANTEED AT THE FIRE HOUR.
#     >>> Measured 2026-12-04: the pull resolved 0 of 4,869 records at 17:22 ET and 0 on
#     >>> a retry at 17:32 ET, and a direct probe of AAPL/INV/EVRL over a 11/28-12/05
#     >>> window returned rows only through 12/03 - the session's row was ABSENT, not
#     >>> mis-specified. The 2026-12-03 session's table WAS available to that session's
#     >>> own fire, so the lag is VARIABLE and cannot be assumed either way. PROVE it
#     >>> with a direct probe before believing the pull, and when the row is missing,
#     >>> publish on the venue's settled print and say so - the close basis in the
#     >>> Coverage table must then name the venue, not the consolidated table.
python3 /workspace/eod_scripts/fetch_eod_consolidated.py --symbols /workspace/work/symbols.csv \
    --session <YYYY-MM-DD> --out /workspace/work/nasdaq_hist.json
python3 /workspace/eod_scripts/patch_eod_consolidated.py \
    --consolidated /workspace/work/nasdaq_hist.json --venue /workspace/work/venue_info.json \
    --history /workspace/work/history_patched.jsonl --session <YYYY-MM-DD>
#     then re-run the venue stage with --skip-info --skip-range so CONFIRMED/UNCONFIRMED is
#     assigned against the CORRECTED closes (it reuses the venue records, re-pulls the
#     independent reading and rewrites the settle map in place):
python3 /workspace/eod_scripts/fetch_eod_venue.py --symbols /workspace/work/symbols.csv \
    --out /workspace/work/venue_info.json --settle-map /workspace/work/settle_map.json \
    --history /workspace/work/history_patched.jsonl --quotes /workspace/work/quote_batch.json \
    --session <YYYY-MM-DD> --threads 96 --skip-info --skip-range

# 4. the BASE assembly - it owns the numeric format and the price source
python3 /workspace/eod_scripts/build_eod_base.py <YYYY-MM-DD> <PRIOR-YYYY-MM-DD> \
    /workspace/work/vendor_refs.json /workspace/work/history_patched.jsonl \
    /workspace/work/quote_batch.json /workspace/work/base.csv \
    /workspace/work/cnbc.json /workspace/work/venue_info.json <PRIOR-CSV> \
    /workspace/work/settle_map.json

# 5. derive the columns, the flags, the carrier map and the manifest
python3 /workspace/eod_scripts/eod_derive.py --base /workspace/work/base.csv \
    --history /workspace/work/history_patched.jsonl --vendor /workspace/work/vendor_refs.json \
    --session <YYYY-MM-DD> --out us-eod/<YYYY-MM-DD>.csv --manifest /workspace/work/manifest.json \
    --prior-csv <PRIOR-CSV> --quote-prev /workspace/work/quote_prev.json

# 6. build the report FROM the published CSV (never hand-written)
#    --close-label states the session's ACTUAL close time. On a HALF-DAY (the Friday after
#    Thanksgiving closes at 1:00 PM ET) the default "16:00 ET" would be a false statement
#    about the close of record, so the run reads the venue's settled stamp and passes it.
#    Read it on one liquid name at the start of the run:
#      curl -s -A "Mozilla/5.0" "https://api.nasdaq.com/api/quote/AAPL/info?assetclass=stocks" \
#        | python3 -c "import json,sys; d=json.load(sys.stdin)['data']; \
#           print((d.get('secondaryData') or {}).get('lastTradeTimestamp'))"
python3 /workspace/eod_scripts/build_eod_report.py --csv us-eod/<YYYY-MM-DD>.csv \
    --manifest /workspace/work/manifest.json --history /workspace/work/history_patched.jsonl \
    --session <YYYY-MM-DD> --out us-eod/<YYYY-MM-DD>.md --source-health <source_health.json> \
    --prior-csv <PRIOR-CSV> --close-label "<the session's close time>" \
    --close-basis "<the source the close ACTUALLY came from>"
#    `--close-basis` states the close column's basis in the Coverage table. The builder's
#    default says "consolidated ... auction print", which is TRUE only when the exchange's
#    consolidated historical table served the session. Measured 2026-12-04: the table had
#    not published the 2026-12-04 row at 17:45 ET (a 11/28-12/05 window returned rows only
#    through 12/03), so the run shipped on the venue's settled print - and the default
#    basis string would have published a FALSE statement about the source of 4,757 closes.
#    Always pass the basis the run actually used.

# 7. the GATE - fetched at run time, demanded by its capability marker, then run.
#    The cron sandbox's cwd is not a repo checkout, so tools/check_eod_artifact.py
#    is NOT on disk: fetch it over the ladder and refuse any copy without the marker.
mkdir -p /workspace/tools
C=/workspace/tools/check_eod_artifact.py
for U in \
  "https://api.github.com/repos/karizaco/maxhermes-migration/contents/tools/check_eod_artifact.py?ref=main" \
  "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/tools/check_eod_artifact.py" \
  "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/tools/check_eod_artifact.py" ; do
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \
      -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$C.tmp" "$U" 2>/dev/null
  else
    curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" -o "$C.tmp" "$U" 2>/dev/null
  fi
  if [ -s "$C.tmp" ] && ! head -c 200 "$C.tmp" | grep -q '"message"' \
     && grep -q 'CHECKER_VERSION: eod-artifact-2026-11-23.1' "$C.tmp" 2>/dev/null; then
    mv -f "$C.tmp" "$C"; break
  fi
  rm -f "$C.tmp"
done
if [ ! -s "$C" ] || ! grep -q 'CHECKER_VERSION: eod-artifact-2026-11-23.1' "$C" 2>/dev/null; then
  echo "check_eod_artifact.py: UNAVAILABLE (no copy carrying CHECKER_VERSION: eod-artifact-2026-11-23.1) - do NOT publish an artifact that was not gated"
  exit 1
fi

python3 "$C" --csv us-eod/<YYYY-MM-DD>.csv --md us-eod/<YYYY-MM-DD>.md \
    --prior-csv <PRIOR-CSV>
```

**The settle contract has its own fault-injection test** — a checker that has never been
observed FAILING is a claim, not a check:
`python3 tools/test_eod_settle_contract.py` (8 cases: the valid artifact passes; an empty
`settle_status`, an off-vocabulary `settle_status`, a `NO_BAR` row carrying a close, a
non-integer `settle_round`, a report whose settle counts disagree with the CSV, and a
report with no settle evidence are each rejected).

**The checker is INDEPENDENT of the builder** — it re-implements the issuer-grouping rule
instead of importing `eod_derive.py`, because a checker that shares code with the thing it
checks cannot catch a bug in that code. It asserts: every required column is present;
`data_quality` is never empty and never off-vocabulary; every `CAP_CARRIED` row names a
row of the SAME issuer; no `HIGH_LOW_UNAVAILABLE` row has a populated high/low; no close
sits outside its own range; no missing value is written as zero; `market_cap_usd` equals
`market_cap`; the implied share count is plausible; the TL;DR has exactly three bullets;
the Market read is a table with ≥ 6 numeric rows; the Coverage table reports both
populated and per-flag counts; and the Method section states the cap currency and the
conversion direction.

## 7b. The universe assertion — the filter runs on a NULLABLE tag

**The US universe comes from the vendor's `country_iso='US'`, and that tag is NULLABLE.** The
vendor nulled `country_iso` on three US-listed preferred lines (BFS-P-D, HL-P-B, SPE-P-C)
between the 2026-11-05 and 2026-11-06 runs, and the 11-06 universe silently shrank from
4,896 to 4,892 rows because of it — plus one row (CCXI) the vendor deleted outright.

**So the run must assert the universe it published against the universe it pulled:**
`count(DISTINCT symbol) WHERE country_iso='US'` must equal the number of rows written, and
the delta must be published in `## Coverage` ("universe: N rows pulled, M written, K lines
dropped because the vendor's country tag was null or the row was deleted"). A silent delta is
a universe change nobody can see — and the "do not change the universe" rule means the change
must be VISIBLE even when the vendor caused it.

## 7c. A failed assertion is REPAIRED, not skipped

The checker is a hard gate, but **a failed assertion must never cost the day's artifact.**
When an assertion fails, repair the offending cell (empty it and flag the row, or recompute it
from the source) and push — then report the failure and the repair in the reply. A missing
word in one cell is not a reason to publish nothing; an unpublished artifact is a gap the
auditor will flag and a session the trader will not have.

## 8. What did NOT change (do not re-litigate these)

- **The universe and the floor.** The ~4,900-row US set with a settlement-stamped close is
  the right shape.
- **A close is never published outside its own range.** Where the daily bar cannot bracket
  it, the vendor's day range is used and the row is flagged `RANGE_ADJUSTED`; where neither
  brackets it, high/low are left empty and the row is flagged `HIGH_LOW_UNAVAILABLE`.
- **A missing value is empty, never zero.**
- **The base session fields are not restated by the derive stage.** It adds columns and the
  carrier rule; it does not change a price, a volume, a P/E, a sector or a name. The only
  base value that changes is `market_cap` on a row that now carries its issuer's cap.

### 8b. The Nasdaq venue is REACHABLE - and how to tell a transport failure from an outage (2026-12-24)

**The venue was never down.** The 2026-12-21 and 2026-12-23 sections above describe
`api.nasdaq.com` as unreachable from the Cloud egress ("HTTP 000, curl exit 92, 0 bytes, on
4,862 of 4,862 symbols"). Measured on the 2026-12-24 fire, **the endpoint answers HTTP 200**:
the failure was the TRANSPORT and the USER-AGENT.

| how the request was made | result (2026-12-24) |
|---|---|
| `curl` with the scripts Chrome/120 UA | exit 92 (HTTP/2) / exit 28 (HTTP/1.1), 0 bytes |
| `urllib` with the SAME Chrome/120 UA | every request hangs to its timeout |
| `urllib` with a plain `Mozilla/5.0` UA | **HTTP 200 in 0.1-0.6 s**, 38/38 sampled symbols |

So the published `fetch_eod_venue.py` / `fetch_eod_settled.py` were changed to pull Nasdaq over
`urllib` with a plain `Mozilla/5.0` UA (the capability markers are unchanged). The venue sweep
returned **4,802 of 4,857 settled prints in 419 s** and the close of record was the exchange own
auction print again.

**The rule.** *A venue sweep that returns 0 prints is a TRANSPORT fact until proved otherwise.*
Before publishing a degraded close basis, re-probe the endpoint with a plain `Mozilla/5.0` UA
over `urllib` and a single symbol. The bridge market-recap cross-read (the 2026-12-21 fallback)
is a third opinion, not a substitute for the exchange own record.

**And the settlement stamp still decides the session length.** On a half-day the stamp reads
"Closed at <date> 1:00 PM ET" on every settled print - so the `secondaryData` block, not a
holiday table, tells the run to pass `--close-label "1:00 PM ET (EARLY CLOSE)"` and publish the
short-session `rel_volume` caveat. On 2026-12-24 (Christmas Eve) the stamp read
"Closed at Dec 24, 2026 1:00 PM ET" on 4,801 of the 4,802 settled prints.
# Steps — International (cron `5edfb4aa…`) — v2 + compute-opt flow

### The summary.md skeleton (fixed order — load-bearing)

The summary's structure is **fixed**. The section list has been stable since 2026-10-30, so the
defect was never the section list — it was what the movers table **contained**: one flat list
that mixed regions, mixed in below-the-cap names, and mixed in names with no catalyst, under a
report with no TL;DR. Follow the order below exactly. Do not add, drop or reorder sections. If a
section has nothing in it, say so in one line — do not delete the heading.

```
# Cron #05 eod-international-daily — <Weekday, DD Month YYYY>
## TL;DR
## Market context
## Top movers
## Below the gate
## No catalyst
## Method, source health & caveats
```

- **Title** — `# Cron #05 eod-international-daily — Wednesday, 04 November 2026`. Weekday spelled
  out; it tells the reader which session this is without a lookup.
- **`## TL;DR`** — **exactly 3 bullets**, each one line:
  1. What global markets did (the shape), with the name count.
  2. **The one most consequential move** — the single name or sector that changed the tape.
  3. **The caveat that changes how to read it** — the one thing that makes the numbers mean
     something other than what they look like.

  A fourth bullet is a defect. **One of the three names the foreign moves that have a US-listed
  line** — a US trader needs to know which of these are reachable.
- **`## Market context`** — three tables, in this order:
  1. **Coverage** — `Region | Venues | Universe | Unique instruments | Written | Floor (USD) |
     Excluded: no cap | Excluded: below floor | Excluded: below volume | Excluded: issuer
     unresolved | Excluded: cap mismatch | Carry-over rows | Off-official rows`, with a totals
     row. The per-reason counts come straight from `_excluded.json`; they are not estimates.
  2. **Index levels** — `Region | Index | Close | Change | Session date | Source`, one row per
     region. The session date is the trading day the close belongs to, not the run's date. Where
     an official close and a third-party quote disagree, the official close is published and the
     delta appears in the cell (venue-official price rule). **The `Change` cell is the
     PERCENTAGE change only (`+0.65%`, `-0.51%`) — never an absolute point change — and the table is
     sorted by percentage change, highest first.**
  3. **Regional breadth** — `Region | Rows | Median | Up / down / flat | Min | Max`, computed
     from the written rows. An index move and the typical name regularly disagree; publish both.
- **`## Top movers`** — **one table per region**, one row per name, largest absolute move first
  within the region. Every row carries `us_listing`, the cap, and the **catalyst in the row**:
  what was actually sourced, with its source and its date. A name with **no sourced driver** does
  not appear here — it goes to `## No catalyst`. A mover table with a no-catalyst row in it is
  diluting the actionable half of the file.
- **`## Below the gate`** — the names that moved and would have been published **but for the cap
  floor alone**: they clear the volume gate and the move threshold, and their cap is below the
  movers table's floor. Published, because a −24.72% move is not noise. One row per name, with
  its move and its cap, and the reason it is here stated.
- **`## No catalyst`** — the names that moved with **no sourced driver**: no company release, no
  filing, no analyst action, and no sourced sector or macro move behind them. Separate, so they
  do not dilute the mover table. One row per name, with its move and its cap.
- **`## Method, source health & caveats`** — three subsections, in this order:
  1. **Method** — the universe rules, the per-region floors, the FX table with its source and
     its date, the venue-collapse rule, the **cap carrier rule** (primary line,
     `cap_source_symbol`, the cross-venue check) and the **venue-official price rule**. State the
     CSV column count when it differs from the previous session, and list the files written.
  2. **Source health** — one table: `Source | Query / URL | Status | Result`. Mandatory, even
     when every source was healthy.
  3. **Caveats** — every structural caveat that changes how the numbers read, including rows
     whose close is a carry-over from an earlier session.

**Sector rotation** (mean and median `change_pct` per sector over the liquid subset) is not a
section of its own — it goes under `## Method, source health & caveats` as a short paragraph. It
explains the tape better than any index level and it costs nothing, because it uses the same
rows.

### The chat reply's index-levels table

The chat reply leads with the 16 region headline indexes, in the chat's own shape:

```
| region | change | index | close |
|---|---|---|---|
| tw | +0.23% | TAIEX | 38,976.81 |
```

- **The `change` column is the PERCENTAGE change only** (`+0.23%`, `-0.51%`) — never an
  absolute point change.
- **The column order is `region | change | index | close`** — the move first, so the eye lands on it
  before the level.
- **The table is sorted by percentage change, highest first.**
- The chat table carries the 16 region headline indexes. The summary's index levels table carries
  the same 16 rows plus the TOPIX and the STOXX Europe 600, and keeps the session date and the
  source cell on every row — so the two tables agree on every number they share.

### The assertions — run them, do not eyeball them

Four checks, and the artifact is not finished until they pass:

1. **No unaccounted cap.** Every row's `market_cap` either comes from its own line or from a
   `cap_source_symbol` that resolves to the same issuer. Assert it row by row — a carried cap
   with an unresolved issuer is a defect, not a row to publish.
2. **Every excluded row has a reason**, and the Coverage table's per-reason counts equal the
   counts in `_excluded.json`.
3. **The summary's tables and the CSVs agree.** The number of names published in each region's
   mover table, `## Below the gate` and `## No catalyst` tables equals the number the builder
   marked for publication, and every ticker in those tables exists in that region's CSV. Assert
   it — a summary row for a ticker the CSV does not contain is a fabricated row.
4. **Every mover row carries `us_listing`**, and every non-empty `price_conflict` cell parses as
   `official=… source=… third_party=… delta=…`.

`scripts/intl_assert.py` performs all four against a built directory. Run it before the push.

### The machine-readable companions

Three machine-readable files ship beside the CSVs. The cron prompt points at this section for
their contract, so **this section is the source of truth** for them.

**`_manifest.json`** — the per-day facts a consumer reconciles against:

```json
{
  "date": "YYYY-MM-DD",
  "generated_at": "<iso8601 UTC>",
  "provenance": "<one sentence: source, region count, FX provider and rate date>",
  "market_cap_unit": "USD",
  "price_currency": "listing (the `currency` column)",
  "change_pct_unit": "percent",
  "csv_columns": 18,
  "fx_source": { "provider": "<provider>", "updated_utc": "<ts>", "per_usd": { "EUR": 0.0 } },
  "floors_usd": { "<region>": { "floor_usd": 0, "min_volume": null } },
  "regions": {
    "<region>": {
      "universe_rows": 0,
      "unique_instruments": 0,
      "written": 0,
      "excluded": {
        "no_market_cap": 0,
        "below_cap_floor": 0,
        "below_volume": 0,
        "issuer_unresolved": 0,
        "cap_issuer_mismatch": 0,
        "stale_venue_print": 0
      },
      "carryover_rows": 0,
      "off_official_rows": 0,
      "mover_rows": 0,
      "below_gate_rows": 0,
      "no_catalyst_rows": 0,
      "floor_usd": 0,
      "min_volume": null,
      "file": "<region>.csv",
      "venues": ["<exchange>"]
    }
  },
  "totals": { "written": 0, "excluded": 0 }
}
```

- **`excluded` is the PER-REASON count**, and it is the source of the Coverage table's exclusion
  columns — the two must be equal, and `scripts/intl_assert.py` asserts it. The flat
  `excluded_no_market_cap` / `excluded_below_floor` keys are gone: a closed reason set with a
  fixed home per reason cannot grow a sixth reason without another flat key.
- **`mover_rows`, `below_gate_rows` and `no_catalyst_rows`** are the counts the summary
  publishes. The summary's tables must match them exactly, per region.
- **`csv_columns`** states the schema width, so a consumer reading a mixed archive can tell
  which days are 14-column and which are 18-column without guessing from the header.
- **The reconciliation identity holds per region:**
  `unique_instruments == written + sum(excluded.values())`. A region that fails it has lost or
  double-counted rows.

**`_excluded.json`** — one key per region, each a list of the rows that did not make the CSV.
**Every row carries a non-empty `reason` from the closed set above**, plus `ticker`, `name`,
`exchange`, `close` and `volume`. A row with an empty reason is a build defect, not a row to
publish.

**`_carryover.json`** — the instruments that did not trade, with each one's `last_trade_date`.
`last_trade_date` walks BACK through the prior files, never forward.

**Carry-over rows (instruments that did not trade) are disclosed, not hidden.** The screener
returns the last session's close and change for a row that did not trade today, which is true of
the instrument but false as a statement about the day. Keep the rows as the source returned them
(the schema is fixed at 18 columns), list the affected tickers in `_carryover.json` with each
instrument's last trade date, state the count in the report, and exclude them from every movers
list.

**How to DETECT a carry-over (2026-11-04, cron #05) — compare the close EXACTLY, never with a
tolerance.** A row is a carry-over when its close equals the close in the **prior session's file**
AND either the row's volume is zero (no print at all) or the row's `change_pct` is non-zero
(the scanner's `change` field is a stale leftover from an earlier session). Resolve the prior
session's file per region — for a market that was shut the day before, that is the last file it
actually has, not yesterday's date.

  - **Use exact string equality on the stored representation** (compare the value as it is written
    to the CSV). An absolute tolerance is a false-positive generator: with a 0.005 tolerance,
    Bellevue Gold's A$1.31 close was flagged "unchanged" against the prior session's A$1.315 —
    which is a **0.4% real move**, and it is exactly the kind of half-cent print the tolerance was
    supposed to catch. On 2026-11-04 that one rule produced **4 phantom carry-overs in Australia
    alone**; with exact matching the count dropped to the true 89.
  - **The prior session's close is the right anchor**, because a row that did not trade today
    still carries the last session's close. The scanner's own `change_abs` is not a substitute: it
    is relative to the instrument's own previous close, which for a stale row is an even earlier
    session.
  - **`last_trade_date` walks back**, not forward: keep walking the prior files until a row with
    non-zero volume or a different close is found, and report that date. A Spanish name that has
    not printed since 28 October must not be stamped with yesterday's date.

### Catalyst research: do it INLINE with `web_search` — do NOT fan out to subagents (2026-11-04)

The artifact's **Top movers** table needs a dated, sourced catalyst for each of roughly 14 headline
movers plus the largest mover per region — on the order of 100 lookups across 16 regions. That is
the only part of this routine that is genuinely open-ended, and it is where a run can lose all of
its time.

**Measured 2026-11-04: two background research subagents were spawned — one for the
Canada/Australia/Japan/Taiwan cluster, one for the twelve EU venues — and neither produced a usable
per-ticker result inside the run window.** Both were still mid-research when they were canceled
(the EU agent had identified the macro driver and nothing else; the other had built a todo list of
the gold cohort). **Every catalyst that was actually published came from the main session's own
`web_search` calls**, and the fan-out cost roughly 25 minutes of wall clock for nothing that reached
the artifact.

**So: research the catalysts inline, in the main session.** The recipe that worked on 2026-11-04:

- **Batched two `web_search` calls per turn**, each covering several names, and go after the
  **biggest movers first** — the top 14 of the movers table plus the 16 per-region maxima. A
  search per ticker is the wrong shape; a search per *cluster* (all the Canadian gold names, all
  the European bank names) is what actually resolves.
- **Yahoo's dated news API is the fastest per-ticker route**:
  `https://query2.finance.yahoo.com/v1/finance/search?q=<SYMBOL>&newsCount=12` — the
  `providerPublishTime` field dates each item, which is the only way to separate a 2026 release
  from the same company's 2025 one. Always check the year before quoting a number.
- **Exchange and index levels are not catalyst research** — they come from the Yahoo chart API and
  the press cross-check, and are a separate step from the per-ticker attribution.
- **When nothing company-specific exists, say exactly that** and name the driver you DID source
  ("no company-specific release found — precious-metals bid: gold +2.9–3.4% to ~$4,050/oz"). Never
  publish an unattributed guess, and never dress a sector move up as a company event.
- **A subagent's output is a lead, not a source.** If you do delegate, every line it returns must be
  independently re-sourced before it is published, and the delegation must be time-boxed. On
  2026-11-04 the delegated half of the work had to be redone from scratch.

The 2026-11-04 artifact's movers tables carry catalysts sourced this way — company IR releases and
datelines (Heidelberg Materials' 4 Nov Q3, Pandora's Q3, Wolters Kluwer's nine-month update, M6's
3 Nov Q3, Yamato/Farallon's 2 Nov filing), exchange wires (ANSA on Technoprobe's CTO exit, Reuters
on the TSX and the gold move, Irish Times on Glanbia), and analyst actions (Morgan Stanley's
Soitec downgrade) — with "no company-specific release found" wherever the move was purely the
sector's.

**On Cloud there is no `run_intl_cron.py` - the build is a REFERENCE implementation published
with this spec.** `scripts/build_intl_eod.py` (capability marker **`INTL_EOD_V2`** - the
2026-11-23 build, which adds `--closed-regions` so a CONFIRMED closed market can be removed
from the artifact; `INTL_EOD_V1` is the 2026-11-19 build) is the Cloud
stage-2 build: it takes the per-country scanner pulls and the FX table and writes the 16 per-region
CSVs, the issuer groups, the cap carrier, the venue collapse, the floors and the carry-over
detection. It is parameterised (`--date --work --out --prior-dir --prior-history-dir
--prior-dates`) and it reproduces the 2026-11-19 artifact **byte-for-byte** on all 16 CSVs, so a
run that uses it can be checked against the published file rather than re-derived by eye. **It is a
reference, not a mandate**: a run that re-derives the build must still apply every rule in this
spec - the matcher rules above, the cap carrier, the venue collapse, the contract-adjustment rule -
because the script implements them, it does not define them.

The cron prompt is intentionally short (~1.5KB). All orchestration logic lives in `run_intl_cron.py` with two CLI subcommands:

### `run_intl_cron.py plan` — pure planning, no MCP calls

```
python run_intl_cron.py plan --today YYYY-MM-DD \
  --csv-root "research\historical_eod" \
  --universe-cache-root "research\universe_cache" \
  --enrichment-cache-root "research\enrichment_cache"
```

Returns a JSON plan with:
- `skip_regions` — holiday/weekend hits (no MCP, no CSV write)
- `screener_refresh` — regions whose universe cache is stale (>7 days)
- `stock_prices` — `{region: [tickers...]}` for regions to refresh
- `yahoo_batches` — `[[(tv, yt), ...]]` of ≤10 pairs each
- `movers_regions` — Tue-Thu default; forward-fill non-movers from yesterday
- `audit` — call counts (skip_count, screener_refresh_count, stock_prices_regions, yahoo_batch_count, yahoo_call_count)

### `run_intl_cron.py finalize` — assembles CSVs from MCP responses

```
python run_intl_cron.py finalize --today YYYY-MM-DD \
  --csv-root "research\historical_eod" \
  --universe-cache-root "research\universe_cache" \
  --enrichment-cache-root "research\enrichment_cache" \
  --responses <path-to-mcp-responses.json> \
  --audit-log "research\logs\audit.log"
```

Reads MCP responses, writes per-region CSVs, refreshes the enrichment cache for next time, appends audit lines, runs regression detection against the 7-day median row count per region.

### Cache layer

Three cache files, all under `research\`:

- **`universe_cache\<region>\tickers.json`** — ticker universe per region, TTL=7 days. Refreshed by `pull_international.py` running the screener; consumed by `stock_prices` daily.
- **`enrichment_cache\cache.json`** — per-ticker `{volume, pe_ratio, sector}` with field-level TTLs (default 1d/30d/30d). Refreshed by `finalize` after Yahoo calls; consulted by `plan` to decide what to enrich.
- **`holiday_calendar`** — in-process per-exchange holidays for 2025-27 (`holiday_calendar.py`). 16 regions × 3 years, used by `plan` to skip non-trading days. **It is a hint, not a fact** — see the calendar guard above; `scripts/market_session_probe.py` is what decides.

## Holiday calendars are a HINT — verify the session before skipping a region (international run)

This section applies to the **international** run (cron #05), the only one that skips regions.
`holiday_calendar.py` is a hand-maintained table of 16 exchanges x 3 years, and it **has been
wrong in a way that deleted a real trading session**: Greece's Ochi Day was listed as 2026-10-27
instead of 10-28, and the ATHEX was open and traded on 10-27 (Yahoo daily bars for ALPHA.AT,
EUROB.AT, TPEIR.AT, GEKTERNA.AT, MOH.AT and ETE.AT all carry a 10-27 session). Six dates in the
Greek list were wrong, all of the same class of error — a mis-derived Orthodox date or a shifted
national holiday. The Greece list was corrected on 2026-11-03 against Euronext Athens' own
holiday table, but **the same class of error can exist in any of the sixteen tables, and none of
them is machine-verified.**

**So never skip a region on the calendar alone.** `scripts/market_session_probe.py` answers the
question the calendar only guesses at — *did this market actually trade on this date?* — from
the exchange's own session bars:

```bash
python3 market_session_probe.py --region eu-gr --date 2026-10-27
# VERDICT region=eu-gr date=2026-10-27 traded=yes source=ALPHA.AT last_bar=2026-10-27
```

The rules:

- **`traded=yes` → INCLUDE the region.** The market traded. A calendar that says otherwise is
  wrong: include the region, and report the calendar error in the artifact's `## Caveats` and in
  the reply. This is exactly the 2026-10-27 Greece case.
- **`traded=no` → the market did not trade.** Skip it, and say so in `## Source health`.
- **`traded=unknown` → you do not know.** A source that could not be reached, a date outside the
  fetched window, or a date after the last session. **Unknown is never a licence to skip.** Treat
  it as a trading day, write the region, and note the uncertainty. Only a confirmed `no` may
  remove a region from the artifact.
- Run the probe for **every** region the calendar would skip, not just the ones that look
  doubtful. A skip is a deletion from the historical record and it needs a positive
  confirmation.

### A CONFIRMED closure removes the region — and the probe's `unknown` after the last session must be CONFIRMED, not assumed (2026-11-23)

On 2026-11-23 the probe answered `traded=unknown` for **Japan** with the reason
`after_last_session (last bar 2026-11-20)`. A date after the exchange's last bar is ambiguous
on its face — it can mean the market was shut, or that the vendor has not published the bar
yet. **Ambiguity is not a licence to skip, and it is not a licence to publish a fake session
either.** The closure must be CONFIRMED, and there are three cheap confirmations, all of which
the 2026-11-23 fire ran before deciding:

1. **The exchange's own session bars, per instrument, not only the index.** Yahoo's daily bars
   for `^N225` AND for TSE constituents (`9984.T`, `7203.T`, `6758.T`, `8306.T`) all stopped at
   2026-11-20. A single missing index bar is lag; every constituent missing the same day is a
   closure.
2. **The venue's own holiday calendar.** JPX publishes its 2026-2027 market holidays, and
   `Nov. 23 (Mon.) Labor Thanksgiving Day` is on it (jpx.co.jp market-holidays page). The
   derivatives notice adds the reason: the JPX Group ran BCP testing from 21 to 23 November.
3. **The scanner's own staleness.** The Japan pull returned the 20 November session verbatim -
   `TSE:9984` close 3,025 with a -14.4755% change and volume 109,918,800, byte-identical to
   the 20 November published row - and the index scan returned the same Nikkei close and the
   same -5.06% change as the 20 November session. A scanner that repeats yesterday's close
   AND yesterday's change is not reporting a session.

**⇒ A CONFIRMED closure means the region is REMOVED from the artifact**, and the removal is
disclosed in four places: no `<region>.csv`, no rows in any movers table, a `closed_regions`
block in `_manifest.json`, and a note in `## Market context` plus the region's own row in the
**index table** carrying the LAST session's close with THAT session's date in the cell. The
index row is what keeps the report's index table at 16 comparable rows instead of quietly
dropping one.

**⇒ DO NOT build a closed region from the scanner's stale pull.** The scanner's `change` field
for a shut market is the LAST session's change, so building it writes that day's date against
the previous session's close AND its previous session's move - on the 2026-11-23 fire that
would have published 1,347 Japanese rows dated 23 November, 1,333 of them carrying the 20 November
move, among them SoftBank's -14.48% of 20 November. The artifact would assert a session that never
happened. The per-instrument
carry-over contract does not apply to a whole market: carry-over rows are for an instrument
that did not trade inside a market that DID, and the region-level `closed_regions` record is
the machine-readable form of "there was no session here".

The probe covers the 16 regions of this skill. There is no Yahoo index symbol for the ATHEX, so
Greece probes a liquid ATHEX constituent (`ALPHA.AT`) instead. Use `--audit --from … --to …` to
sweep a whole date range across every region at once.

## Compute optimization summary

| Lever | Mechanism | Cost impact |
|---|---|---|
| **Universe cache** | stock_screener runs only when stale (>7d) | 16/day → ~2/day average |
| **Holiday skip** | `plan` returns `skip_regions`; cron does nothing | ~10 wasted runs/year → 0 |
| **Movers default (Tue-Thu)** | forward-fill non-movers from yesterday's CSV | stock_prices 16 → 4/day Tue-Thu (75% off) |
| **Enrichment cache (foundation)** | per-ticker TTL on volume/pe/sector | Yahoo 800/day unchanged with default TTLs; see "Cache TTL tuning" |
| **Drop shibui cross-listed** | removed from default flow | 30 shibui/day → 0 (was opt #7) |
| **Shorter cron prompt** | orchestration in helper script | agent runtime ~60% off; 4KB → 1.5KB prompt |

## Cache TTL tuning

The enrichment cache is in place but its default TTLs don't actually reduce Yahoo call volume:

- `volume` TTL = 1 day → "stale" every cron run → refresh every day for top-N
- `pe_ratio` TTL = 30 days → refresh once per month
- `sector` TTL = 30 days → refresh once per month

Yahoo's `compare_stocks` returns ALL 3 fields per call. So a ticker with `volume` stale triggers a full refresh, even if `pe` and `sector` are still fresh. With default TTLs, the cache effectively gates only the 1-in-30 day where `pe`/`sector` alone need refresh — saving ~3% of calls, not 80%.

**To actually cut Yahoo calls, raise `volume` TTL** by passing `--volume-ttl-days 5` (or higher) to the helper. At TTL=5 days, only every 5th cron run refreshes volume; the other 4 days return cached data. Trade-off: volume in the daily CSV is up to 4 days stale for non-mover tickers. For backtest/append-only use this is fine; for live screening use yesterday's CSV.

```
# Conservative (default — no real Yahoo savings)
python run_intl_cron.py plan --volume-ttl-days 1 ...

# Aggressive (80% Yahoo reduction, 4-day-stale volume for non-movers)
python run_intl_cron.py plan --volume-ttl-days 5 ...
```

The orchestrator already pairs this with movers-mode default Mon-Thu — movers always get fresh volume regardless of TTL.

## Parallelization

| Stage | Calls | Recommended batch size | Notes |
|---|---|---|---|
| `stock_screener` (cache refresh) | ≤16/week per region | 5 | Independent per region |
| `stock_prices` (daily refresh) | 16 (or 4 in movers mode) | 4 | One per region, batches if >2000 |
| `compare_stocks` (Yahoo) | depends on cache hit rate | 6 | ≤10 pairs per batch |
| `stock_data_query` (shibui cross-listed) | 0 by default (opt-in) | n/a | Was opt #7 |

All four stages can run in parallel — the only dependency is that Yahoo enrichment needs the `stock_prices` output to know which tickers to translate.

## Hard rules

- **Never use `research/watchlist.yaml` as the universe** — that's personal trade tracking.
- Never overwrite an existing day's file.
- Never include position data, P&L, or anything account-specific — pure market data only.
- If a data source fails for a ticker, write the row with empty numeric fields (do NOT write `"N/A"`).
- Do not invent values for missing fields.
- `market_cap` is USD and the prices are in the listing currency — see the units contract above.
  Do not change either without restating the affected sessions.
- Every cron fallback branch must **accept the partial result, write the artifact, and stop** — never chain deeper MCP calls.

## Out of scope

- Pre-market data (use pre-market brief skill for that).
- Per-second intraday ticks — daily OHLCV only.
- Multi-day history — shibui-finance owns that; this skill just appends today's row.

## Known limitations

- **Cross-listed tickers** (CA:RY, JP:8306, TW:2330, AU:BHP, DE:SAP) appear in both US and intl CSVs with potentially different `change_pct` (different close times). No dedupe yet. (Pending improvement.)
- **CSVs are uncompressed** — ~14MB/day × 250 trading days = ~3.5GB/year. (Pending improvement: gzip.)
- **Top-N coverage gap** — non-top-500 tickers have blank volume/pe/sector. Raising top-N to 1500 cuts schema coverage from ~5% to ~15% of rows but triples Yahoo call cost. (Pending: enable once volume TTL is raised.)
