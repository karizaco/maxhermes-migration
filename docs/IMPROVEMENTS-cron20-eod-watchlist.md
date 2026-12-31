# IMPROVEMENTS — cron #20 (eod-watchlist-csv-snapshot)

Running notes on what the routine's data path does in the Cloud runtime. Written by the
2026-11-05 fire. The routine's own skill spec is `cloud-prompts/skills/eod-watchlist-snapshot/SKILL.md`;
this file records the findings, the skill spec carries the rules.

---

## 1. The exchange's `/info` settlement stamp is NOT proof that its PRICE is the close (2026-11-05)

**The defect.** On the 2026-11-05 session, `GET api.nasdaq.com/api/quote/{SYM}/info` returned
`secondaryData.lastSalePrice` with the stamp **"Closed at Nov 5, 2026 4:00 PM ET"** — but the
VALUE was a **pre-auction print from roughly 15:57 ET**, for every name checked:

| name | Nasdaq `secondaryData.lastSalePrice` | true 16:00 ET close | gap |
|---|---|---|---|
| AAPL | $345.1551 | **344.17** | +0.29% |
| MSFT | $537.705 | **535.93** | +0.33% |
| NVDA | $182.29 | **181.60** | +0.38% |

Two independent reads agree on the lower number and one vendor disagrees with them, so the
**stamp is not the value**. The values also carry 3–4 decimals on names whose tick is a cent
(345.1551, 537.705) — the signature of a derived snapshot, not of a trade print — and each one
equals that name's ~15:55–15:57 ET intraday print.

**How it was caught.** The published close is the consolidated 16:00 ET auction print. It was
validated against an independent quote service (CNBC / CTA), which stamped `last_time`
`2026-11-05T16:00:00-0500` and matched exactly on 36 of 41 sampled names (the other 5: four
penny names differing by <0.1%, and one preferred line where CNBC resolved the COMMON line
because of its own symbol form).

**The rule.** A settlement STAMP is not a price. **A vendor's close is only publishable after it
has been checked against at least one independent reading** — the Yahoo regular-session final
bar (the synthetic last bar, `O=H=L=C`, volume 0, which carries the official close) and the
independent quote service are the two cheap checks. If the exchange's value disagrees with the
independent reading by more than ~0.6%, the exchange value is stale, whatever its stamp says.

**The tell, in one line:** if the vendor's close is ABOVE the last minute's traded price by more
than a tick and the session was falling into the close, the vendor is serving a pre-auction
snapshot.

**Why this matters more than one bad session.** The 2026-11-04 file published 4,839 closes from
that same field and Cboe confirmed 16/16 of the top movers — so the field was correct YESTERDAY
and wrong today. A routine that trusts it unconditionally will publish a wrong close for the
whole universe on exactly the sessions where the two disagree.

---

## 2. Two symbol-translation bugs, both silent, both class shares

Class-share tickers are the whole difficulty: `shibui` writes `ABR-P-D`, Yahoo serves `ABR-PD`,
and Nasdaq serves `ABR^D`. Two mappings in this run were wrong and BOTH produced silent
no-data, not errors:

- **Yahoo**: `base + "-P" + rest[1:]` turns `ABR-P-D` into `ABR-P-D` (the hyphen survives), so
  ~358 preferreds never resolved. Correct: `base + "-" + rest.replace("-","")` → `ABR-PD`.
- **Nasdaq**: `base + "^" + rest[1:]` turns `USB-P-H` into `USB^-H`, so ~339 symbols returned
  "Symbol not exists". Correct: `base + "^" + rest.replace("-","")[-1]` → `USB^H`.

**The rule.** Build one mapping table per vendor and TEST it against the vendor, and never let
a fallback silently substitute a different security: a plain-base fallback (`LEN-B` → `LEN`)
returns the CLASS A COMMON line's price, which is a different security's number, not a missing
one. A resolved-but-wrong symbol is worse than an unresolved one, because it is not visible.

---

## 3. The shibui bridge's `LIMIT/OFFSET` pagination is UNSTABLE without a unique `ORDER BY`

`SELECT ... LIMIT 200 OFFSET n` returned **duplicated and missing rows** across pages: 5,463
rows fetched in 28 pages produced only 2,972 distinct symbols. Adding `ORDER BY symbol` (a
unique key) fixed it — 5,463 rows, 5,463 distinct. Without `ORDER BY` the engine's row order is
not stable between queries, so page boundaries overlap.

**Second trap:** concurrent paging makes shibui throttle. At 6 concurrent workers it started
returning empty bodies mid-sweep; **keyset pagination** (`WHERE symbol > :last ORDER BY symbol
LIMIT 200`, sequential) fetched all three tables — universe 4,896, valuation 5,463, fundamentals
5,463 — with zero gaps.

---

## 4. The daily bar's settle stamp is a bar-timestamp test, and the bar can be the prior session

`chart/{SYM}?interval=1d&range=1d` returns ONE bar. On 2026-11-05, 993 of 4,896 symbols were
still serving the **prior** session's bar at 17:00 ET, and 288 more settled on a later pass
(a second `range=1mo` sweep at ~17:35 ET recovered them). The settle test is
`bar timestamp >= 21:00Z` on an EST date — **never a hardcoded offset**, derive it.

---

## 5. The numeric formatter (4 sig figs, integers >= 100000) — regression-tested, still exact

The US file's rule: prices to 4 significant figures with trailing zeros stripped, **except
values >= 100000, which keep full precision** (`869710.37`, not `869710`); `volume` and
`market_cap` are integers; `change_pct` and `pe_ratio` are 4 sig figs. A plain `%.4g` is the
trap — it renders 830500 as `8.305e+05`.

**The test that proves the formatter:** re-format every numeric string in the PREVIOUS
published file and compare byte-for-byte. On 2026-11-05 this reproduced **35,802 of 35,802**
strings from `us-eod/2026-11-04.csv`. Keep running it every fire — it is the only check that
catches a silently changed formatter.

---

## 6. The vendor's `LIMIT`-style pagination and the `general_info` universe are stable — but the
cap carrier is not a heuristic

The vendor (shibui `valuation`) stamps its company-level cap on ONE class row per company and
leaves the siblings null. **The carrier is the vendor's own row** — never re-derive it by volume
(LILA carries the cap over LILAK despite 4× the volume). On 2026-11-05 the vendor's rows were
dated 2026-11-04 (its EOD ingest lags a session), so each cap was **rescaled by today's
close-to-prior-close ratio**; preferred rows carry no cap at all, because every quote service
reports the ISSUER's common-share count on a preferred line.

The 3-way cap vote (vendor / quote service / exchange screener) resolved 4,506 populated caps:
3,810 kept the vendor's figure, 671 re-stated from the quote service, 25 from the exchange
screener, and 282 rows where two independent sources agreed with each other and not with the
vendor.

---

## 7. Run shape that worked (2026-11-05, 16:01 ET → ~19:00 ET)

window check → skill fetch → shibui universe/valuation/fundamentals (keyset, sequential) →
Nasdaq `/info` sweep 4,896 symbols (96 threads, ~6 min) + a 340-symbol class-share fix-up →
Yahoo `v7/finance/quote` batch (123 calls, ~80 s) → Yahoo chart daily-bar sweep (48 threads,
~7 min) → a second pass for 290 unsettled rows + a `range=1mo` re-sweep for 288 more →
TradingView america scanner (20,196 rows, 2 calls) → Nasdaq bulk screener (1 call) →
CNBC/CTA cross-check (54 names) → assemble → formatter regression test → report → push
(verified by SHA-256 against `origin/main`).

**Result:** 4,896 rows, 4,840 settled closes, 4,889 volumes, 4,506 caps, 2,781 trailing P/Es,
4,528 GICS sectors, 56 rows that did not trade.

## 8. The close drifts after the close, and the bar series is not dividend-adjusted (2026-11-06)

**Result:** 4,892 rows, 4,775 settled closes, 4,775 volumes, 4,738 caps, 2,626 trailing P/Es,
4,527 GICS sectors, 117 rows with no session close. The formatter reproduced **36,034/36,034**
numeric strings of the 2026-11-05 file byte-for-byte. The independent checker passed 27/27.

**Three findings, all of them silent.**

1. **The close is not settled at 16:0x — the volume is.** A history pull at 16:01 ET and one
   at 16:10 ET agreed on every session volume (median ratio 1.0000) but **disagreed on 150 of
   4,775 session closes**. So the close keeps moving for ~10 minutes after the volume has
   frozen, and a single early pull publishes 150 closes that are not the official close. The
   fix is a second pass with the LATER bar winning. The synthetic final 1-minute bar
   (O=H=L=C, volume 0) is the close of record; the vendor's `/info` "Closed at 4:00 PM ET"
   stamp is not (2026-11-05).

2. **The price history is SPLIT-adjusted but NOT dividend-adjusted, so the bar's prior close
   is the wrong denominator for `change_pct` on an ex-distribution date.** SITE Centers
   (SITC) went ex a $3.00 special distribution on 2026-11-06: the raw bar basis reads
   **-81.3%** (3.57 -> 0.6678) and the official move is **+17.2%** (0.57 -> 0.6678). The
   quote service's `previous close` is dividend-adjusted. 37 of 4,775 rows differ by more
   than 2% between the two bases; the published `change_pct` now uses the adjusted basis, and
   the derived columns stay on the split-adjusted series (so `gap_pct` and the 52-week
   extremes inherit the artefact on a distribution date — the artifact says so).

3. **"No session bar" is not "did not trade".** 117 rows had no bar: 43 last traded earlier,
   and **70 carry a sub-second CTA closing print** that the daily-bar feed does not publish
   and that Yahoo's own quote service timestamps to an earlier session. Where the two sources
   disagree on the price AND on whether a print occurred, no close is published.

**One builder defect, fixed here:** `build_eod_report.py` aggregated the sector move with
`statistics.mean()` over a list that could contain NaN, so **one row with a close and no
`change_pct` printed `+nan%` for its whole sector** (Financials, Utilities — 22 such rows
this session). The sector read now excludes non-numeric moves. Verified on the published
artifact: the Market read table carries no `nan`.

**Run shape that worked (2026-11-06, 16:00 ET -> ~16:30 ET):** window check -> skill fetch ->
shibui `general_info` universe (4,892 rows, keyset) -> shibui `valuation` + `ownership_stats`
(the vendor's own carrier map, 4,147 caps, 4,370 floats) -> Yahoo `v7/finance/quote` batch
(4,892/4,892 in 20 s) -> Yahoo chart daily history, **two passes** (4,892 symbols each,
~30/s) -> merge (later pass wins) -> base assembly -> `eod_derive.py` -> `build_eod_report.py`
-> the checker -> push (verified byte-identical against `origin/main` via the contents API).

---

## 9. The base assembly owns the numeric format, and the settle window is ~40 minutes (2026-11-09)

Written by the 2026-11-09 fire. The routine's own skill spec carries the rules
(`cloud-prompts/skills/eod-watchlist-snapshot/SKILL.md` §2c).

**The defect the checker did not catch.** `eod_derive.py` copies the base session fields
**verbatim** — it formats only what it computes. A base assembly that handed over raw floats
therefore published `close = 1.2400000095367432`, `high = 1.2649999856948853` and
`volume = 2167698.0` — and **every existing assertion still passed (28/28)**. The archive's
numeric rule (4 significant figures, trailing zeros stripped, values ≥ 100000 at full
precision, integers for volume/cap/float) is part of the published contract, and nothing
asserted it.

Fixed in the repo, not in the prompt:
- `tools/check_eod_artifact.py` re-implements the formatter independently and asserts every
  numeric cell byte-for-byte (101,066 cells on the 2026-11-09 file, 0 drift). Fault injection
  confirmed it bites: injecting the exact defect fails the checker and names the cell.
- The base assembly must widen the high/low **in formatted space**, so the published close can
  never sit outside the published range after rounding.

**The settle window is longer than 10 minutes, and the quote price is not the auction close.**
The first history pass (16:21–16:27 ET) was still drifting; a second pass (16:31–16:39 ET)
changed the close on **2,001 of 4,775** session bars. The 1-minute final bar (`O=H=L=C`,
volume 0) is the close of record and it agrees with the SECOND pass on 48/48 sampled names.
The quote service's `regularMarketPrice` disagrees on 3 of 4 spot-checked names (AGL 113.87 vs
the auction print 114.02; AP 5.955 vs 6.00; ALG 140.74 vs 140.97) — it is a last-trade quote,
not the 16:00 ET auction print. **Take the close from the settled daily bar, keep the later
history pass, cross-check against the 1-minute final bar.** The quote service still owns the
market cap, the trailing P/E and the dividend-adjusted prior close.

**The vendor's EOD tables lag the session.** `shibui` carried no `2026-11-09` row in
`stock_quotes` (latest `2026-11-06`), so session prices cannot come from the vendor; it
supplies the universe, the carrier caps, the floats and the GICS sectors.

**The universe moved by +3 net and it is published, not absorbed:** 4,895 rows this session
against 4,892 on 2026-11-06 — AGLT, BFH-P-C, BFS-P-D and INJC now carry the vendor's
`country_iso='US'` tag, ALDF no longer does.

**Run shape that worked (2026-11-09, 16:01 ET → ~17:00 ET):** window check → skill + shared
blocks + the four derive scripts (capability marker) → one joined keyset sweep of the vendor
(33 pages, universe + carrier caps + floats + trailing P/E + sector in ONE query per page,
which keeps the metered bridge inside its daily allowance) → Yahoo `v7/finance/quote` batch
(4,895/4,895 in 9 s, cookie + crumb) → Yahoo chart daily history, TWO passes (later wins) →
base assembly (formatted) → `eod_derive.py` → `build_eod_report.py` → the checker → push
(verified byte-identical against `origin/main` via the blob API).

**Result:** 4,895 rows, 4,775 settled closes, 4,774 verified changes, 4,739 caps, 2,927
trailing P/Es, 4,527 GICS sectors, 120 rows with no session bar, 29/29 assertions passed, and
the formatter reproduced 100,037 of 100,037 numeric strings of the 2026-11-06 file
byte-for-byte.

---

## 10. The close of record is the VENUE's settled print, not the vendor's daily bar (2026-11-11)

Written by the 2026-11-11 fire. The skill's §2c said "take the close from the settled daily
bar". That holds for LIQUID names and is wrong for thin ones, and the archive itself proves
which side is right.

**The evidence.**

1. **The archive is already on the venue's basis.** `us-eod/2026-11-10.csv` carries HAIN's
   11-10 close as **0.135**. Nasdaq's own consolidated record for that session
   (`/historical`) says **0.135** — and Yahoo's daily bar for the same session says **0.14**.
   Two independent reads say 0.135; only the vendor's bar dissents.
2. **The gap is material on today's tape.** The venue's settled print
   (`api.nasdaq.com/api/quote/{SYM}/info` → `secondaryData.lastSalePrice`, stamped
   "Closed at 4:00 PM ET") and Yahoo's settled daily bar agree within 0.01% on **2,652 of
   4,774** rows, within 0.1% on **3,847**, within 0.5% on **4,460**, and differ by **0.5% or
   more on 314 rows (14 above 5%)**: MDBH 1.51 vs 1.7195, APUS 2.11 vs 2.36, TVGN 5.47 vs
   6.00, VRM 6.45 vs 6.99.
3. **CNBC/CTA corroborates the venue**, not the bar: its `last`, stamped `16:00:00-05:00`,
   equals the venue's print on every sampled name with a material gap (MDBH 1.51, TVGN 5.47,
   VRM 6.45, HFBL 22.76). **CNBC's `last` is the last trade including the extended session** —
   it is the close only when the stamp is exactly 16:00:00 (the ETFs came back stamped
   16:10/16:15 = after-hours prints). That is the trap: read the stamp, not the price.
4. **Yahoo's 1-minute synthetic final bar is not the close on thin names.** It is `O=H=L=C`
   with volume 0, but on those names it carries the session's HIGH or LOW (TVGN 6.00 = the
   day's high, against a 5.47 close). It agrees with the published close on 3,847 of 4,762
   names — a cross-check, not a price source. (The skill's §2c claim that it agrees 48/48 was
   measured on liquid names, where the last trade before the bell ≈ the auction print.)

**The rule now in the skill.** The US file's close is the **venue's settled print**; the
vendor's daily bar is the cross-check and the SERIES for the derived columns. The session
bar's close is replaced by the venue's print before the derived columns are computed, so one
row carries one price. A row whose session bar the vendor does not publish still gets the
venue's close (72 rows on 2026-11-11); a row with no print anywhere keeps empty price cells
(45 rows) — never a borrowed price.

**Three traps this run also found.**

- **The range must be the range that brackets the published close.** With the venue's close
  as the price, the vendor's daily bar brackets it on only ~4,364 of 4,774 rows; 410 rows
  take their high/low from the venue's day range (`RANGE_ADJUSTED`) and 18 publish NO range
  at all (`HIGH_LOW_UNAVAILABLE`) because neither the bar nor the venue's range brackets
  their close. A close is never published outside its own range.
- **The base assembly owns the numeric format, and the derive stage copies it verbatim.**
  A base that hands over raw floats publishes `close = 1.2400000095367432` and every other
  assertion still passes. The published scripts now do the formatting, and
  `tools/check_eod_artifact.py` asserts every numeric cell byte-for-byte.
- **The bar drifts for ~40 minutes after the close.** The 16:05 ET pass and the 16:35 ET
  pass changed the session close on **1,957 of 4,907** names. Two passes, later wins.

**Result:** 4,891 rows, 4,846 settled closes (4,812 from the venue's print, 34 from the
settled bar), 4,828 published ranges, 4,735 populated caps, 2,920 trailing P/Es, 4,521 GICS
sectors, 117 rows with no session bar, 29/29 assertions passed, and the formatter reproduced
every numeric string of the 2026-11-10 file byte-for-byte.

**Also published in this session** (the base assembly had no repo script — it was
re-improvised at every fire):

- `scripts/build_eod_base.py` (marker `EOD_BASE_V1`) — the base assembly: the numeric
  format, the price source, the range rule, the carrier-cap rescale.
- `scripts/merge_eod_history.py` — merges the two history passes, the later winning.
- `scripts/patch_eod_session_closes.py` — puts the venue's settled print into the session bar
  before the derived columns are computed.


---

## 10. The settle wall, measured and replaced with a probe loop (2026-11-12)

**The wall is a data-latency wall, and it was measured twice before anything was changed.**

| measurement | result |
|---|---|
| 2026-11-10, a 16:05 ET pull vs a 16:42 ET pull | **1,531 of 4,794 session closes moved (31.9%)**, the largest by 8.45% |
| 2026-11-11, a 16:15 ET pull vs a 16:47 ET pull | **142 of the 443 names that already had a session bar at 16:15 still moved (32.1%)** — BGMS -5.62%, APUS +4.89%, CRD-B -3.06% |
| the drift rate across the whole 16:05→16:11 window | **FLAT at 29–35%** — pulling later inside that window bought nothing |
| the LIQUID core at 16:12 ET | already final (the daily bar matched the 1-minute final bar on 39/40) |
| the universe at 16:15 ET | 90.4% of a 490-name sample carried the session bar; the rest kept moving until ~16:45 |

**So the wall is a THIN-NAME wall, and a fixed sleep is a guess.** The old shape pulled the
whole universe twice, 40 minutes apart: 9,818 requests, half of them wasted, and the second
pass was blind — it re-fetched names that had already settled and still missed names that
had not. (The 2026-11-11 run's two passes changed the close on 1,957 of 4,907 names.)

**The fix is DETECTION, not a longer sleep.** `scripts/fetch_eod_settled.py` (marker
`EOD_SETTLE_V1`) pulls the universe once (pass 1, a year of daily bars — the derived columns
come out of it) and then **probes** until the feed stops moving: every `--probe-interval`
seconds it re-pulls a **stratified sample** — half from the LOWEST-liquidity names (the thin
names are where the drift and the big relative moves live), half at random, plus every name
that moved in an earlier round or still has no bar. The probe measures **two** things per
symbol: the vendor's session bar (`range=5d`: 1.6 KB against 24.1 KB) **and the venue's
settled print** — the thing that is actually published. The loop exits on **two consecutive
quiet rounds** with the residue size unchanged (the residue never empties: ~5% of the
universe never publishes a session bar, so an empty residue is not a thing that happens).

**INVARIANT:** every symbol that ever changed is re-pulled every round until it stops
changing, so the published close is the latest value the feed ever showed.

**The confirmation source was measured, and the obvious one is wrong.** The TradingView
America scanner (2 POST calls, ~20,350 lines, ~3 seconds) agrees with the **vendor's daily
bar** on **4,497 of 4,526** rows (99.4%) and with the **venue's print** on only **67.8%** —
TV corroborates the BAR, not the venue, so using it to confirm the published close would
flag 1,450 rows where the venue is right and the bar is wrong. (It also settles LATER than
the vendor's feed: at 16:12 ET on 2026-11-11 its close matched the settled close on only
10/40 liquid names against Yahoo's 39/40.) The confirmation is therefore **Yahoo's 1-minute
final bar** — a different feed — and where that bar carries the session's high or low
instead of the close (thin names) the row is published as **`UNCONFIRMED`**, never smoothed.

**CNBC/CTA is only usable inside the session window:** outside it `last_time` degrades to a
DATE (`"2026-11-11"`) and the "stamped exactly 16:00:00-05:00" test cannot be applied — and
its `last` then carries a later print (MDBH 1.72 against the venue's 1.51).

**The cap is now published on the session's price basis.** The vendor's cap table lags the
session (its rows are dated T+1), so the issuer's **share count** is taken from the vendor's
carrier row and multiplied by the published close; where a second reading (the quote
service's own market cap) disagrees with the vendor's share count by more than 25%, the
second reading wins — the vendor's cap is off by orders of magnitude for ~300 micro-caps.
`market_cap / close` is therefore exactly the issuer's share count on the published basis.

**New in the repo (procedure only — the prompt and the schedule are untouched):**

- `scripts/fetch_eod_universe.py` — ONE joined keyset sweep of the vendor: the universe,
  the carrier caps, the floats, the trailing P/E and the sector in one row per symbol, ~25
  bridge calls instead of ~66 (the bridge is metered per CALL, not per row).
- `scripts/fetch_eod_quotes.py` — the Yahoo `v7/finance/quote` batch (cookie + crumb). The
  handshake trap: `fc.yahoo.com` answers HTTP 404 **and still sets the cookie**, so
  `urllib` never sees it and the whole quote path gets abandoned.
- `scripts/fetch_eod_settled.py` — pass 1 + the settle probe loop → the history and the
  settle map.
- `scripts/fetch_eod_venue.py` — the venue's settled print (Nasdaq `/info`) + the
  independent confirmation → the settle map's `CONFIRMED` / `UNCONFIRMED` / `NO_BAR`.
- `scripts/build_eod_base.py` — now also carries the settle evidence and the cap's share
  count correction.
- `tools/test_eod_settle_contract.py` — the fault-injection test for the settle contract
  (8 cases; a checker never observed failing is a claim).
- `tools/check_eod_artifact.py` — five new assertions: the `settle_status` vocabulary, the
  `NO_BAR`/close rule, the `settle_round` format, at least one `CONFIRMED` row, and the
  report's settle evidence agreeing with the CSV.

**The published schema is 32 columns** (the base 14 + 16 derived/provenance + `settle_status`
+ `settle_round`); the first 14 are unchanged, so a consumer reading by position keeps
working. The archive now holds 14-, 30- and 32-column files.

---

## 2026-11-12 — a DEAD TradingView universe pull, removed rather than repaired

This file's `fetch_eod_venue.py` was created by the 2026-11-12 fire and shipped with a
**TradingView universe pull** (`fetch_tv()`) that **was never wired in** — nothing called it, and
the `--no-tv` flag ("skip the TradingView confirmation") controlled nothing at all. Two reasons it
had to go rather than be repaired:

1. **It was the wrong source.** Measured 2026-11-11, the TV America scanner agrees with the
   VENDOR'S DAILY BAR on 4,497 of 4,526 rows (99.4%) and with the VENUE's settled print on only
   **67.8%** — TV corroborates the BAR, not the venue, so it must not confirm the published close.
   The live confirmation is Yahoo's 1-minute FINAL bar (a different feed, so agreement is real
   corroboration). The pull was rejected on the merits and then left in the file anyway.
2. **Its shape lost names.** It paged the universe on `sort {"sortBy":"close"}` — a LIVE column, so
   the page order is not stable between requests. Measured 2026-11-12: **20,342-20,345 names
   against a `totalCount` of 20,347** (2-5 missing) and **two identical pulls returned different
   name sets** (IVRO, LYCA in one run only; AGCCF in the other). The stable sort (`{"sortBy":"name"}`)
   returned 20,347 == `totalCount`, every time. The `totalCount == rows returned` check cannot see
   this — it is a SET test.

**Landed:** the dead pull is deleted (with a module note recording both reasons and the
measurement), `--no-tv` is kept but documented as an honest **no-op** so an existing invocation
cannot fail on it, and `tv_candidates()` survives as the symbol-form helper it always was.

**The LIVE exposure was in the SKILL, not the script:** the cross-venue ADR pull was specified in
prose as "13,376 rows in three calls (`range` caps at 6,000 per call)" — a PAGED pull the agent
builds at run time, with no completeness check. It is now **one call with `range [0,20000]`** (the
scanner's page cap), sorted by `name`, with an assert that the distinct names equal `totalCount`:
a failed pull is a failed pull.

Full evidence and the fleet-wide rules: `docs/IMPROVEMENTS-2026-11-12-tv-scanner-pull-completeness.md`.
Guard: `tools/test_tv_pull_completeness.py`.

---

## 2026-11-12 fire — the venue's LIVE block was published as the close (fixed, and the
## probe loop's "drift" was this defect in disguise)

### What the run found

The 2026-11-12 fire published its first artifact from the venue's **LIVE** price block and
caught it in review. The venue's `/info` endpoint carries two price blocks, and the difference
between them is the difference between a close and a tape:

| block | stamp | what it is |
|---|---|---|
| `secondaryData.lastSalePrice` | **"Closed at Nov 12, 2026 4:00 PM ET"** | the official 16:00 ET **auction print** — the close of record |
| `primaryData.lastSalePrice` | "Nov 12, 2026 5:26 PM ET" | the **LIVE** print; after the close it carries an **extended-hours** trade |

Measured on a pull made at 18:15 ET:

- **AAPL** primary `$354.79` @ 5:26 PM ET vs secondary `$354.88` @ "Closed at 4:00 PM ET"
- **JPM** primary `$342.80` @ 5:26 PM ET vs secondary `$342.98` @ "Closed at 4:00 PM ET"
- **WMT** primary `$125.8152` @ 5:26 PM ET vs secondary `$126.19` @ "Closed at 4:00 PM ET"

**Yahoo's 1-minute FINAL bar corroborates the SECONDARY print** (AAPL 354.88) — a different feed,
so the agreement is real corroboration, and it is what proves the secondary block is the auction
close while the primary block is the live tape.

### Two consequences, both measured

1. **The published close was an after-hours price.** An after-hours price sits OUTSIDE the
   session's own range, so the range pass had to fall back to the venue's day range for **817
   rows** under the live print against **384** under the settled print. Correcting the source
   raised the independently `CONFIRMED` rows from **2,842 → 3,503** and moved `UNCONFIRMED` from
   **2,045 → 1,345**.
2. **The settle probe loop's "drift" was this defect in disguise.** The loop read the live block,
   so it measured the **after-hours tape ticking**, not the close settling: **122 symbols still
   "changed" in round 12 at 17:08 ET** (1,199 over the 12 rounds), the loop never reached two
   quiet rounds, and it hit its `--max-rounds` cap. The published close does not depend on the
   probe — it comes from the settled print — so the artifact was correct once the source was
   fixed, but the drift *measurement* was worthless until then.

### A third gap: the Market read had no index table

The vendor's `country_iso='US'` universe carries equities, not ETFs, so the index proxies and the
sector ETFs were never pulled — and the equity-only history produced a Market read with **no
index rows** and **all 11 sector-ETF columns at `n/a`**. `fetch_eod_settled.py` now fetches
`PROXY_SYMBOLS` (SPY, QQQ, IWM, DIA, RSP + the eleven sector ETFs) alongside the equities; the
2026-11-12 artifact's Market read carries SPY −0.35%, QQQ −0.32%, IWM −1.64%, DIA −0.38%,
RSP −0.87% and every sector ETF.

### Landed

- `fetch_eod_venue.py` — the close comes from the **settled** block; the primary print is used
  only when a symbol serves no settled print AND its primary stamp is still inside the regular
  session (a stamp after 16:00 ET is an extended-hours print, not a close). The record carries
  `close_source`, `primary_price` and `primary_stamp` so the choice is auditable.
- `fetch_eod_settled.py` — the probe loop measures the same settled block, so it is a drift
  measurement again; and it pulls `PROXY_SYMBOLS`.
- `build_eod_report.py` — takes `--prior-csv` and **states the column count when it differs from
  the prior session** (30 → 32 columns on 2026-11-12, adding `settle_status` and `settle_round`),
  and the settled-print rule is now in the artifact's `## Method & caveats`.
- The skill spec states the settled-vs-live rule with the measurements.

All three scripts are **fetched at RUN time**, so these fixes land on the next fire with **no
`cron_update` and no prompt drift**.

**Artifact:** `us-eod/2026-11-12.csv` (4,893 rows, 32 columns) + `us-eod/2026-11-12.md` +
`us-eod/2026-11-12.manifest.json` in `karizaco/minimax-cloud-outputs` (`main`, commit `cbbe8b5`).
Checker: 34/34 assertions pass; the settle fault-injection test 8/8; the numeric formatter
reproduces the prior session's 99,869 numeric cells with **0 drift**.

---

## 2026-11-14 — the venue stage's three pulls now run CONCURRENTLY (the ~19 minutes off the critical path)

### What was measured, and what it cost

The venue stage is three data pulls: the venue's **settled print** (`/info`, 4,890 symbols),
the venue's **own day range** for the rows no other range brackets (`/summary`, ~400-600
rows), and the **independent reading** (Yahoo's 1-minute final bar, 4,890 symbols). Run one
after the other they cost, measured on 2026-11-12:

| pull | measured |
|---|---|
| the venue's settled print | 255 s — and **777 s** on the second run of the same sweep (Nasdaq's throttle is 3x) |
| the venue's day range | ~10 min for 605 rows (**0.4 req/s** measured sequentially; ~1 row/s at 64 threads) |
| the independent reading | ~9 min for 4,890 (8.8 req/s, the Yahoo egress ceiling) |

**26-35 minutes after the probe exits** — and none of it was waiting for the market.

### What changed

- **OVERLAP A — the independent reading runs concurrently with the venue sweep.** The 1-minute
  final bar is a pure data pull that does not depend on the venue; only the COMPARISON does.
  It now runs in its own thread for the whole sweep.
- **OVERLAP B — the day-range pass STREAMS.** The candidate ranges (the vendor's bar range and
  the quote service's day range) are a PRE-PASS over the history and the quotes — no venue
  needed — so the moment a row's close arrives, the row's range need is decided and the
  venue's own day range is pulled for it **while the sweep is still running**. The range pass
  no longer follows the sweep; it interleaves with it. The row-selection rule is unchanged
  (a row needs the venue's range only when no candidate range brackets its close).

### Measured, on the 2026-11-13 session (a full re-run of the whole pipeline)

| stage | measured |
|---|---|
| the vendor sweep (25 bridge calls) | 63 s |
| the quote batch | 6 s |
| pass 1 (4,906 symbols, a year of bars) | 340 s |
| the probe loop (2 quiet rounds on settled data) | 4.8 min |
| **the venue stage — sweep + streamed range + independent reading, CONCURRENT** | **418 s = 7.0 min** |
| patch + base + derive + report + checker | ~1 min |

**The venue stage went from 26-35 minutes to 7.** The artifact is unchanged: **34/34**
assertions passed and **4,823 of 4,846 closes (99.53%) are identical to the fleet's published
2026-11-13 file** (23 differ, all thin names, the largest 4%).

### The wall clock, with the numbers

The publish time is now dominated by the SETTLE, not by the code:

```
16:00  start
16:02  the universe + the quote batch
16:05  pass 1 done (340 s)
16:45  the feed's quiet   <- the thin tail's last ingestion; NO source publishes it earlier
16:49  the probe exits (two quiet rounds, +4 min)
16:56  the venue stage (7 min, everything concurrent)
17:00  the artifact is built, pushed and verified
```

**The floor is the settle itself (~16:45).** The code removes the waste around it: the blind
second pull of 4,909 symbols is gone, the 27-minute idle is a measured wait, and the three
venue-stage pulls no longer queue behind each other.

### One window caveat the re-run made visible

The venue's day range is **only populated close to the session** — a Saturday-morning re-run
got `N/A` from `/summary` for the illiquid names, so 4,561 rows publish a range against the
in-window run's 4,842. Outside the window those rows publish an EMPTY range (flagged
`HIGH_LOW_UNAVAILABLE`), never an invented one.

---

## 2026-11-16 — the probe's detector is BATCHED, and the venue polls on its own cadence

### What the 2026-11-13 fire actually put on the wire

The settle probe loop is the only part of the routine that makes thousands of requests, and
it runs against the two sources that throttle. Measured on the 2026-11-13 fire:

| pull | requests |
|---|---|
| the vendor's session bar, one symbol per request | **5,593** (466 probe names x 12 rounds) |
| the venue's settled print, one symbol per request | **5,593** |
| the DUPLICATE chart re-pull after every bar movement | **765** |
| **total** | **~11,951** |

That is ~53 s of pure wait per round against a Yahoo egress measured at 8.8 req/s, and the
repo's own numbers record the Nasdaq endpoint taking **777 s on its second pass instead of
255 s** - the loop was throttling the very source the next stage depends on. The probe set
was 423-503 names per round, above its own `--probe-size 300`, because the residue held
every symbol that had **ever** changed (765 by the last round) and could never shrink.

### Three changes, none of which touches what is published

- **THE DETECTOR IS BATCHED.** Yahoo's `v7/finance/spark` carries **up to 20 symbols in ONE
  request** - measured 2026-11-16: 20/20 resolved, 10 back-to-back 20-symbol calls in 1.45 s
  (~138 symbols/second), no cookie and no crumb needed, and class shares resolve once the
  Yahoo form is used (`ABR-P-D` -> `ABR-PD`; `ABR-PD`, `USB-PH`, `AGM-PD`, `BRK-A`, `LEN-B`
  all resolved). The spark close is **ROUNDED** (2-3 dp) and carries no volume/open/high/low,
  so it is a **detector value only**: the movement tolerance is `max(0.005, |close| x
  0.0002)` and the rounding error is ~1e-5 - three orders of magnitude inside it, and
  measured on 15 names (AAPL, BRK-A, the class shares, the thin names) the spark and chart
  closes are indistinguishable to the movement test. **Any symbol the probe decides MOVED is
  re-read from the per-symbol chart**, which carries the full bar and the full-precision
  close - the same bytes as before - and a symbol spark cannot resolve falls back to the
  per-symbol chart, so the detector is never blind for any name.
- **THE VENUE POLLS ON ITS OWN CADENCE.** The venue's settled print is a **stamped** auction
  print; the vendor's daily bar is a series that keeps ingesting. The two do not settle at
  the same time, so the venue is polled **every round while it is still MOVING** and backs
  off to **every other round** once it has been quiet for two consecutive polls; any venue
  movement snaps it straight back to every round. The cadence is set by the EVIDENCE, not by
  a guess - and the run now **reports `bar_moved` and `venue_moved` separately per round**,
  so the next session's data can set it from measurement.
- **THE PROBE SET SHRINKS.** The residue is now the set of symbols that are **still moving**,
  not the set that ever changed. A symbol that moved is re-measured until it stops moving
  and then LEAVES. The invariant is unchanged: every symbol that ever changed is re-pulled
  until it stops changing.

The exit test is unchanged in strength and explicit about the venue: **a round can only be
called quiet when the venue was measured in it**, and the quiet streak counts consecutive
quiet **venue polls** - a round that skipped the venue neither advances nor resets it, so
two quiet polls 8 minutes apart still count as two.

### The contract test, and the bug it caught before it could ship

`tools/test_eod_settle_probe_contract.py` drives the REAL `main()` against a SYNTHETIC
feed - no network, no clock, no sleep - and asserts the invariants above, including the one
that matters most: **a rounded spark close is not a movement**. 15 cases.

**The test caught a bug in this change before it was pushed:** when the venue's print MOVED,
the new value was not stored, so the old value was compared against the new one on every
later round and the venue reported a movement on every round forever. It was caught because
the feed's venue settles while its bar keeps moving - the shape of the real problem.

Five fault injections are each observed to FAIL the test: the venue value not stored on a
move, the cadence never backing off, the spark fallback dropped, a skipped round advancing
the quiet streak, and the ever-changed residue restored (the probe set then grows
monotonically: 7, 7, 11, 15, 16, 20, 22, 26, 28, 30, 31, 32 instead of returning to 7).

### The equivalence evidence

A full re-run of the 2026-11-13 session against the new script, on settled data:

- **3,993 of 4,772 session closes (83.68%) are IDENTICAL** to the old probe's output;
- the probe set fell to **305 names** (from 423-503) and the loop **settled after 2 rounds**
  on data that had already settled;
- the 779 that differ are the names that were **still moving when the old probe hit its
  12-round cap** - the new run reads them settled.

### What this does NOT fix

The **floor** is the settle itself: the thin tail's last ingestion is ~16:45 ET and no
source publishes the auction print earlier, so the loop cannot exit before ~16:49 whatever
it does. The remaining wall clock is a measured wait, and the only way past it is to change
what is published (a two-part artifact), which is a product decision, not an optimisation.

**The capability marker moved to `EOD_SETTLE_V2` for `fetch_eod_settled.py`** and the skill's
fetch ladder demands it, so a stale copy of the script - which would silently put the old
request volume back on the wire - is rejected rather than run.

---

## 2026-11-17 — the published VOLUME is the auction's volume, and the tape keeps filling afterwards

The 2026-11-17 fire published the 32-column file (4,887 rows) on the standard path, and the
settle probe loop hit its `--max-rounds` cap for the second session running - **12 rounds,
758 symbols changed after pass 1, the loop stopped at 16:58 ET**, with 165 names still moving
in the last round. That is the known thin-name wall, not a new defect, and the artifact says
so in its provenance opener and in `## Source health`.

**The new measurement: the published `volume` is systematically BELOW a later consolidated
tape.** The post-close cross-check (40 of the most liquid names, re-quoted after the close
through the bridge's `market-recap`, a source that is not the venue's print) reads:

| measurement | result |
|---|---|
| published close vs the consolidated tape's print | **34 of 40 within 0.1%**; the other 6 differ by 1-2 ticks on sub-$3 names (BURU 0.2211 vs 0.233, SHFS 0.0148 vs 0.015, NIO 2.82 vs 2.81) |
| published volume vs the tape's volume | **the tape is higher on 40/40** - from **0.1% to 25.4%**, median **4.5%** |

Two different things are being measured and both are correct:

1. **The CLOSE differences are the documented thin-name behaviour, not an error.** The
   published close is the venue's 16:00 ET **auction print** (`secondaryData`, stamped
   "Closed at 4:00 PM ET"); the tape's `last` is a LATER off-auction print. On a $0.22 stock
   one penny is 4.5%. The published close is the contract's close of record, it sits inside
   the published range in every case, and 4 of the 6 rows are `UNCONFIRMED` - the file already
   says "no independent reading agreed for this line".
2. **The VOLUME difference is a source-lag fact that no artifact used to state.** The venue's
   settled volume is stamped at the auction; the consolidated tape keeps filling afterwards,
   so a reader comparing this file with a later feed sees a HIGHER volume on the same
   session - by a median of 4.5% and up to 25% on a name like SHFS. `rel_volume` and
   `avg_daily_dollar_volume` inherit the same basis, because they are computed from the same
   history pull.

**What changed:** the fire publishes the cross-check as an eighth `## Source health` row, with
the numbers measured by a script from the run's own artifacts (the published CSV and the
bridge's response) - never typed in by hand. The report is still built FROM the published CSV,
so the row is data, not prose.

**What did NOT change:** the CSV. No close, no volume, no derived column was edited; the
cross-check confirmed the published close and explained the volume basis. The 34 assertions
passed before and after the rebuild.

---

## 2026-11-18 — the probe's drift is the VENDOR'S BAR, not the published close; the max-rounds bound is a SERIES bound

The 2026-11-18 fire published the 32-column file (4,887 rows, 4,850 settled closes) on the standard
path, and the settle probe loop hit its `--max-rounds` cap again — **12 rounds, 773 symbols changed
after pass 1, the loop stopped at 17:01 ET with 158 symbols still moving.** The 2026-11-17 entry
already called this "the known thin-name wall"; this run measures WHAT was still moving, and the
answer changes how the bound should be read.

**The new measurement: `venue_moved` was 0 in every one of the 12 rounds, while `bar_moved` ran
41-104 per round throughout.**

| round | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `bar_moved` | 1 | 104 | 79 | 86 | 67 | 72 | 69 | 75 | 55 | 58 | 41 | 50 |
| `venue_moved` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `still_moving` | 125 | 228 | 187 | 194 | 175 | 180 | 177 | 183 | 163 | 166 | 149 | 158 |
| `no_close` | 124 | 108 | 108 | 108 | 108 | 108 | 108 | 108 | 108 | 108 | 108 | 108 |

The rounds run 16:11 ET -> 17:01 ET on a 4-5 minute cadence, with the venue polled on 7 of the 12
rounds (the back-off cadence the 2026-11-16 change introduced).

The published close is the **venue's settled print** (`secondaryData`, stamped "Closed at 4:00 PM
ET"), and that value did not move once in 55 minutes. What was still moving at the bound was
**Yahoo's daily-bar series** — the source of the derived columns (SMA, ATR, 52-week extremes),
and the input the probe uses to DETECT drift.

**So the `--max-rounds` bound is a SERIES bound, not a CLOSE bound.** Two consequences:

1. **The published close was never at risk from the bound.** The 4,742 rows whose close came from
   the venue were read from a value that was already stable; the probe's exit condition governs
   the vendor's series, which is a different quantity.
2. **"158 symbols still moving" is a statement about the bar, not about 158 unsettled closes.**
   The artifact's `## Source health` row says exactly that ("the residue is published as it stands",
   "the published close source moved 0 times across all 12 rounds"), because a reader who reads
   "still moving" as "still provisional" would distrust 158 closes that were already final.

**What changed:** the `## Source health` row for the probe loop now names the residue AND the
`venue_moved = 0` fact, measured from the run's own settle log. Nothing else moved: the CSV is the
standard 32-column file, 34/34 assertions pass, and the settle contract's 8 fault-injection cases
and the probe contract's cases all pass.

**A note on this run's delivery latency.** The build itself took ~1h20m of wall clock (16:03 ET
start, venue stage finished 17:14 ET). The session then sat **idle for ~8 hours** between the venue
stage and the build stage, and the push landed at **01:21 ET — 9h20m after the 16:00 ET fire.**
The artifact is unaffected (every source was read inside the session's own window), but a latency
figure of "9h20m" describes a PLATFORM HOLD, not a slow routine — the same distinction cron #90's
audit makes between a dispatch record and the real delivery time.

---

## 2026-11-24 — the report builder can publish the PREVIOUS session's `## Source health`

**The trap.** The cron sandbox is NOT wiped between fires: `/workspace/work/` still holds the
previous session's `source_health.json`, `manifest.json`, `venue_info.json`, `settle_map.json` and
`quote_prev.json`. The skill's step 6 hands the report builder a PATH:

```bash
python3 /workspace/eod_scripts/build_eod_report.py --csv us-eod/<DATE>.csv \
    --manifest ... --history ... --source-health /workspace/work/source_health.json ...
```

so a run that does not write a fresh `source_health.json` first publishes the **previous session's
source-health table verbatim** — yesterday's symbol counts, yesterday's CONFIRMED totals and
yesterday's index cross-read, inside today's artifact, with no error anywhere. On the 2026-11-24
fire the artifact was built with the 2026-11-23 table: it claimed "4,882 symbols", "4,839/4,882
settled prints", "3,451 rows CONFIRMED", "4,813 of 4,898 symbols carry a 2026-11-23 bar" and a
market-recap cross-read of "SPY 722.29 +4.71%, QQQ 651.03 +7.00%" — while the session's real
figures were 4,878 symbols, 4,818/4,878 settled prints, 3,185 CONFIRMED and SPY 718.78 -0.49%.
Every row was internally consistent and **the 34-assertion gate passed anyway**: nothing in
`tools/check_eod_artifact.py` ties a source-health cell to the session it belongs to.

**Why it is dangerous rather than merely wrong.** The stale rows are not gibberish — they are
plausible, self-consistent numbers from a real session, so a reader cannot tell them from today's.
It is the same class as the fleet rule "a published LABEL that describes a method must be DERIVED
from the rows it describes": here the label is a whole table, and it was inherited.

**What was done.** The fresh table was written before the rebuild, and the artifact's `##
Source health` now carries the run's own measurements. The detection was manual — the stale table
was visible only because its session dates said 2026-11-23.

**Proposed fix (not yet in the repo).** Two independent guards, either of which would have caught
this:

1. `build_eod_report.py` should REFUSE a `--source-health` file whose rows do not mention the
   session being built (or should stamp the session into every row and assert it), the same way it
   already refuses a `--csv` whose `date` column disagrees with `--session`.
2. The checker should assert that the `## Source health` table's session-bearing numbers are
   consistent with the CSV's own counts — at minimum that no source-health row carries a session
   date other than `--session`.

**This run's own measurements, for the next session's comparison.**

| measurement | 2026-11-23 | 2026-11-24 |
|---|---|---|
| universe pulled / written | 4,882 | 4,878 (BIPC, BKHA, MACI, RLYB deleted by the vendor) |
| settled prints from the venue | 4,839/4,882 | 4,818/4,878 |
| independent confirmation resolved | 4,814 | 4,733 |
| rows CONFIRMED | 3,451 | 3,185 |
| probe rounds | 12 (max) | 12 (max) |
| symbols changed after pass 1 | 818 (bar 808 / venue 2) | 1,044 (bar 741 / venue 308) |
| venue polls / rounds | 9/12 | 12/12 |
| PRIOR_CLOSE_SUPERSEDED rows | 279 | 243 |
| EX_DISTRIBUTION rows | 37 | 71 |
| SPLIT_ADJUSTED rows | — | 19 |

**On `venue_moved`:** on 2026-11-23 the venue's settled print moved **zero** times across all 12
rounds while the vendor's bar moved 41-104 times per round, which showed the `--max-rounds` bound
is a SERIES bound and not a CLOSE bound. On 2026-11-24 the venue moved **308 times** across the 12
rounds (`venue_moved` ran 0/7/13/15/20/25/30/35/32/39/40/52) — the opposite result, on the same
source and the same cadence. So the 2026-11-23 reading was **not** a property of the source: the
venue's auction print DOES keep moving for ~55 minutes after the close on some sessions. The
statement to carry forward is narrower: **the published close can only be trusted as final once
the venue's own settled block has stopped moving**, and this session it never did within the
bound. The residue is published as it stands, and the artifact says so.

## 2026-11-25 — the platform's 30-minute command cap kills the settle stage mid-run; the pipeline must be launched DETACHED

**The trap.** The cron sandbox runs every long command under a **hard 1800 s command limit**, and a
command that exceeds it is KILLED — not paused, not resumed. `fetch_eod_settled.py` is the one
stage that cannot finish inside 30 minutes: pass 1 takes ~6 min and the probe loop runs up to
`--max-rounds 12` at `--probe-interval 240`, i.e. **up to ~55 minutes of rounds**, and it writes
`history.jsonl` and `settle_map.json` only at the very end.

Measured on the 2026-11-25 fire: the first launch was made as a managed background task and was
killed at the 30-minute mark, mid-probe, with the process left as a **zombie** and
`history.jsonl` still carrying the PREVIOUS session's bytes (Nov 24, not Nov 25). Nothing in the
tool output said "killed": the task simply reported `status: failed` with `(no output yet)`, because
the stage's stdout was piped into `tail -40`, which buffers until EOF — so the log that would
have shown rounds 1-12 was lost with the process. The run then had to be restarted from pass 1,
paying the ~55-minute probe cost a second time.

**Why this is a trap and not a hiccup.** The stage's duration is NOT predictable and it is not the
runner's to choose: the 2026-11-24 session needed all 12 rounds (1,044 symbols still changing at
the cap) and the 2026-11-25 session settled after **2** rounds with **0** symbols changing. A fixed
budget cannot cover both. And because the outputs are written only at the end, a kill loses the
whole stage, not just the last round.

**What was done.** The settle stage is now launched **detached**, so it is outside the tool's
process group and survives the command cap:

```bash
cd /workspace/eod_scripts
setsid nohup python3 fetch_eod_settled.py --symbols /workspace/work/symbols.csv \
    --session <DATE> --out /workspace/work/history.jsonl \
    --settle-map /workspace/work/settle_map.json \
    --probe-size 300 --probe-interval 240 --max-rounds 12 \
    > /workspace/work/settled_run.log 2>&1 < /dev/null &
```

and the REST of the pipeline is chained in a second detached shell script (venue stage → patch →
base assembly → derive → report), each stage writing its own log file so a failure is visible
without waiting for the process to exit. Two details matter: the stage's stdout must go to a FILE
(not a pipe into `tail`, which loses everything when the process dies), and the tool call that
starts the chain must return immediately.

**A related trap: the "wait until it exits" waiter is capped too.** `while kill -0 <pid>; do sleep 30; done`
in the foreground is itself a command, so it is killed at 30 minutes as well — and the waiter
cannot be the thing that guarantees completion. Detach first, then poll.

**This run's own measurements, for the next session's comparison.**

| measurement | 2026-11-23 | 2026-11-24 | 2026-11-25 |
|---|---|---|---|
| universe pulled / written | 4,882 | 4,878 | 4,902 (+26 added, -2 removed by the vendor) |
| settled prints from the venue | 4,839/4,882 | 4,818/4,878 | 4,820/4,902 |
| independent confirmation resolved | 4,814 | 4,733 | 4,764 |
| rows CONFIRMED | 3,451 | 3,185 | 3,390 |
| probe rounds | 12 (max) | 12 (max) | **2 (settled)** |
| symbols changed after pass 1 | 818 (bar 808 / venue 2) | 1,044 (bar 741 / venue 308) | **0 (bar 0 / venue 0)** |
| venue polls / rounds | 9/12 | 12/12 | 2/2 |
| PRIOR_CLOSE_SUPERSEDED rows | 279 | 243 | **936** (12 of 12 sampled rows adjudicated against Nasdaq's own 2026-11-24 record — the exchange agrees with the corroborated close, not with the published one) |
| EX_DISTRIBUTION rows | 37 | 71 | 79 |
| SPLIT_ADJUSTED rows | — | 19 | 68 |

**The 936 is the number to look at.** It is 19% of the universe against 279 (5.7%) and 243 (5.0%)
on the two prior sessions, and every sampled row is confirmed by the exchange's own historical
record — so the 2026-11-24 file, not the vendor, is the outlier on those rows. Two candidate
explanations remain open and this run does not settle them: (a) the 2026-11-24 file published a
close that the exchange contradicts (a defect in that fire), or (b) something systematic about the
2026-11-24 session (a large intraday reversal — SPY traded down to 695.45 against a 716.70 close)
widened the gap between the venue's settled print and the vendor's bar. **The next session should
adjudicate the prior session's file the same way this one did — a sample against
`api.nasdaq.com/api/quote/{SYM}/historical` — and publish the count, because until the prior file
is repaired by a separate, deliberately-published repair, a consumer joining two files will
compute a different change % on 19% of the rows.**

---

## 2026-11-30 — the max-rounds bound DOES reach a published field: the INDEX PROXIES' close comes from the bar, not from the venue

The 2026-11-18 entry established that the `--max-rounds` bound is a SERIES bound and not a CLOSE
bound: the published close is the venue's stamped auction print, and `venue_moved` was 0 across all
12 rounds. That held on this session too — **the venue's settled print moved 0 times in 12 rounds**
(`venue_moved=0`, `bar_moved=810`) — so no equity close was ever at risk.

**But one published field is NOT the venue's: the index proxies.** `SPY`, `QQQ`, `IWM`, `DIA`, `RSP`
and the 11 sector ETFs are not in the equity universe — they are pulled as their OWN symbol list,
there is no Nasdaq `/info` print for them, and the report's `## Market read` index table reads their
close straight out of the vendor's bar series. For those 16 names the bound IS a close bound, and
this session caught it.

Measured: the probe hit its 12-round bound at 17:01 ET with **173 names still moving** and **826
symbols changed after pass 1**. A single later re-pull of the session bar (one `range=5d` chart per
symbol, 4,914 symbols, 340 s) found the feed had settled, and **4,163 session bars had changed:
1,076 CLOSES and 3,071 volumes — plus 16 session bars that had not arrived at all during the probe**
(ARCL, BRKH, CAPN, DAAQ, FVAV, HVT-A, IOR, KPET, KRSP, LPBB, OSPR, RREV, SOCA, TDOG, WLYB, YSAG).

The published index proxies were materially stale:

| proxy | published on the bound | settled | delta |
|---|---|---|---|
| SPY | 731.67 | **732.92** | +0.17% |
| IWM | 273.40 | **273.60** | +0.07% |
| DIA | 507.12 | **507.43** | +0.06% |
| RSP | 217.51 | **217.70** | +0.09% |
| XLK | 161.755 | **161.85** | +0.06% |

**The bridge's independent cross-read is what exposed it.** `market-recap get_quotes` (which checks
itself against CNBC) returned SPY 732.92 +0.63% while the report's index table said 731.67 +0.46%.
The two disagreed by 0.17% — **below the 0.6% threshold that would make the bridge win a field
outright, so nothing would have flagged it.** The catch came from reading both, not from a rule.

**What was done.** One repair pass: re-pull the session bar for every symbol, let the newer value
win, then rebuild base -> derive -> report -> gate on the settled bars. The equities' published close
did not change (it is the venue's stamp); what changed was the bar-derived fields — the proxies'
closes, the thin tail's volume, and every derived column (`rel_volume`, the SMAs, the ATR, the
52-week extremes). Rows whose bar moved were re-labelled to probe round 13, and four names whose bar
arrived only in the repair pass (HVT-A, IOR, KPET, KRSP) were reclassified from `NO_BAR` to
`UNCONFIRMED`. **The gate caught them**: "a row with a close is never NO_BAR" failed with 4 — which is
exactly the assertion that made the repair visible instead of silent.

**The generalisation for the next session.** After a probe that ends on its bound, re-pull the session
bar ONCE before the build. A single `range=5d` pass over the universe costs ~340 s and it moved
1,076 closes. **The proxy closes are the published field at risk; the equity closes are not.**

**And the volume corollary.** The venue's consolidated volume corroborates the published bar volume
at a **median ratio of 1.0000** over 4,751 names, so the published session volume is the settled
volume. Today's tape was genuinely heavy: the median name traded **1.24x** its 2026-11-25 volume and
69.1% of names exceeded it, which is why the median `rel_volume` reads **1.08** against 0.85 on
2026-11-25 and 0.39 on the 2026-11-27 half-day. **A reader comparing today's `rel_volume` with the
prior session's must know that the prior session was a 1:00 PM ET HALF DAY and it sits inside
today's prior-30 denominator** — one short session in the denominator pushes today's `rel_volume` up.
Note the direction: the builder's short-session caveat only fires when the median falls BELOW 85% of
the prior session (the half-day case), so on a full session after a half-day it stays silent.

**The sandbox is NOT wiped between fires.** `/workspace/work/` on this fire still held the
2026-11-27 session's `base.csv`, `history.jsonl`, `settle_map.json` and `source_health.json`.
**Every `work/` input was rebuilt from scratch** before stage 0 — the 2026-11-24 lesson — because a
stale `source_health.json` is exactly what the report builder would otherwise have published.

This session's measurements:

| measurement | 2026-11-30 |
|---|---|
| universe pulled / written | 4,898 / 4,898 (+0 added, -4 removed by the vendor: BOW, DV, HCTI, VVOS) |
| settled prints from the venue | 4,829/4,898 |
| independent confirmation resolved | 4,762 |
| rows CONFIRMED / UNCONFIRMED / NO_BAR | 3,363 / 1,500 / 35 |
| probe rounds | 12 (max) + 1 repair pass |
| symbols changed after pass 1 | 826 (bar 810 / venue 0) |
| session bars changed by the repair pass | 4,163 (1,076 closes + 3,071 volumes) |
| venue polls / rounds | 7/12 |
| PRIOR_CLOSE_SUPERSEDED rows | 233 |
| EX_DISTRIBUTION rows | 114 |
| SPLIT_ADJUSTED rows | 26 |


---

## 2026-12-03 / 2026-12-04 - the venue's /info settled print is NOT the exchange's closing price

**The finding.** The archive published the close from the venue's `/info` `secondaryData`
block - stamped "Closed at <date> 4:00 PM ET", the block the 2026-11-12 revision made the
close of record. On the 2026-12-03 session that block disagreed with **Nasdaq's own
consolidated historical table** (`api.nasdaq.com/api/quote/{SYM}/historical`), which is the
exchange's official closing-price and volume record:

| name | published (the /info block) | the exchange's consolidated record | published move | the record's move |
|---|---|---|---|---|
| INV | 0.2636 | **0.275** | +417.9% | **+440.3%** |
| AUID | 0.4216 | 0.4237 | +159.1% | +160.4% |
| SGLY | 4.689 | 4.700 | +44.28% | +44.62% |
| UK | 0.5452 | 0.5334 | -38.05% | -39.39% |

Across the whole universe: **3,189 of 4,869 rows** changed their close (619 by more than
0.5%, 11 by more than 5% - AGXI 46.07 -> 36.13, ESLA 0.322 -> 0.355) and **4,268 rows**
changed volume, **median +1.78%** - the vendor's daily bar *understates* the consolidated
session volume. Liquid names were untouched (AAPL -0.01%, NVDA -0.05%, ABBV 0.00%).

**The adjudication.** On all ten of the largest divergences the **vendor's own daily bar
agreed with the consolidated table** and the `/info` print was the outlier - so the defect
is in the `/info` block, not in the price series. The consolidated table is the same
adjudicator the archive already uses for the prior-session anchor (the 2026-11-23 NVDA
repair), so it wins.

**Two endpoint traps.**

1. The historical endpoint rejects a **single-day** date range: `fromdate=todate=2026-12-03`
   returns **NO rows** for every symbol (4,887 calls, 0 hits). A 7-day window works. The
   first run of the repair pass published 0 hits before this was caught - a silent zero.
2. The volume field prints **"N/A"** on ~10% of the rows. That is a missing value, not a
   zero: the close is kept and the volume is left empty.

**What changed.** The skill spec now carries the rule (the consolidated table is the close
of record, `/info` is the fallback for the 388 symbols the table does not serve) and two
run-time-fetched scripts, `fetch_eod_consolidated.py` and `patch_eod_consolidated.py`
(marker `EOD_CONSOLIDATED_V1`). The pull is **fail-soft**: if it is unavailable the run
continues with the venue print and says so in `## Source health`.

**The repair on the published session.** The 2026-12-03 file was republished on 2026-12-04
with the consolidated record as the close and the volume. The independent confirmation was
re-run against the corrected closes, and the settle evidence tightened sharply:

| measurement | first push | republished |
|---|---|---|
| rows with a close | 4,765 | **4,862** |
| CONFIRMED / UNCONFIRMED / NO_BAR | 2,448 / 2,317 / 104 | **4,582 / 280 / 7** |
| `venue_vs_bar_diff` | 0 | 0 (one row carries one price) |
| RANGE_ADJUSTED / HIGH_LOW_UNAVAILABLE | 275 / 107 | **144 / 24** |
| headline move | INV +417.9% | **INV +440.3%** |

**The lesson.** A published close that no exchange record reproduces is worse than a missing
one: the consumer cannot tell which number is wrong, and the movers table leads with it. Two
endpoints of the SAME venue disagreed, and the archive had trusted the one it had always
used. The independent confirmation caught it only because the vendor's daily bar disagreed
with the `/info` print - the signal was in the file all along and was not being asserted.

---

## 2026-12-04 — the exchange's consolidated table is NOT published at the fire hour, and the report's close basis was a hardcoded claim

**What the session was.** A full session (the venue's settled stamp reads "Closed at Dec 4, 2026
4:00 PM ET" on every liquid name checked), and a MEGA-CAP-LED decline: SPY -1.50%, QQQ -2.64%,
IWM -0.33%, RSP -0.07%. The shape matters more than the headline - 1,945 advancers against 2,635
decliners, a median name of -0.25%, and an equal-weight proxy that was FLAT while the cap-weighted
proxy fell 1.5%. Information Technology carried the day (-2.77% average, XLK -3.76%); Health Care
was the defensive outlier (XLV +1.57%). Universe 4,869 pulled / 4,869 written, with 3 lines added
and 3 removed against the prior session's file (the vendor's own rows changed).

**The finding: the consolidated table had not published the session's row, and the run's own
artifact would have claimed it anyway.** `fetch_eod_consolidated.py` resolved **0 of 4,869 records**,
and a direct probe of AAPL / INV / EVRL over an 11/28-12/05 window returned rows only through
**12/03** - the session's row was ABSENT from the exchange's table, not mis-specified by the request.
The 2026-12-03 session's table WAS available to that session's own fire, so the publication lag is
**variable** and cannot be assumed either way. The fail-soft path (ship on the venue's settled print,
say so in `## Source health`) was taken - and that is where the defect appeared:

**`build_eod_report.py` hardcoded the close basis as "consolidated {CLOSE} auction print"** for the
Coverage table's `close` row. With the consolidated table unavailable, that string is a **false
statement about the source of 4,757 published closes** - the artifact would have told its reader
the closes came from the exchange's consolidated record when they came from the venue's `/info`
settled print. A hardcoded source label is a CLAIM; the basis has to be derived from the source the
run actually used.

**The fix.** `build_eod_report.py` gains `--close-basis` (default unchanged, so a caller that passes
nothing still gets the old string), and the skill's stage-6 command now passes the basis the run
used. The 2026-12-04 artifact says: "the venue's settled 4:00 PM ET auction print (the exchange's
consolidated historical table had not published this session's row - see Source health), checked
against an independent reading".

**What did NOT change.** The CSV is the standard 32-column file; 34/34 checker assertions pass; the
settle contract's 8 fault-injection cases and the numeric formatter's regression both pass
(**99,998 of 99,998** prior-session numeric strings re-format byte-for-byte; today's file has 0
mismatches). The settle evidence: 2,514 CONFIRMED / 2,243 UNCONFIRMED / 112 NO_BAR, deepest probe
round 12.

**Two measurements worth keeping.**

1. **The probe hit its 12-round bound with 685 symbols changed after pass 1** (675 bar moves, **0**
   venue moves - the venue's settled print did not move once across 12 rounds). The mandatory
   repair re-pull then moved **1,221 session closes** and added **10 bars that had not arrived at
   all** (the 12-01 fire: 1,166 closes / 11 new bars; the 11-30 fire: 1,076 / 16). The bar keeps
   ingesting for over an hour after the close, so the repair is part of the pipeline, not a
   conditional fix.
2. **A push that times out in the foreground may still have landed.** The first push attempt ran
   past the foreground limit and was killed; the re-run reported "no change - us-eod/2026-12-04.md
   is already on origin/main", which looked like a duplicate. The commit was in fact already on
   `main` (`76bfd19`) and the blobs are byte-identical to the local files. **Verify with the blob
   API (`GET /git/blobs/<sha>`) before re-running a push** - and note that the contents API's
   `sha`/`size` fields can come back empty under rate limiting, which looks exactly like a 404.

**The consolidated table's publication lag is the open question for the next session.** If it lands
after the artifact is pushed, the venue print is the outlier on the thin names (measured
2026-12-03: 3,189 of 4,869 rows changed, 619 of them by more than 0.5%). The artifact for
2026-12-04 publishes the venue's print and discloses the gap; a later consolidated publication would
refine it, exactly as a later repair refines a prior session.
---

## 2026-12-07 — the change % anchor needs the EXCHANGE'S OWN record for the PRIOR session, and a split is detectable without the event feed

**Two measured defects in the 2026-12-07 fire, both in the `change_pct` anchor, both fixed
before the artifact was published.**

### 1. A FORWARD SPLIT was published as an ex-distribution (-69.34% that was really -8.02%)

**SITM did a 3-for-1 forward split on 2026-12-07.** The evidence is arithmetic, not a press
release: the exchange's own 12-04 close of **424.31 divided by 3 equals the quote service's
141.43652 to five decimals**, and today's close of 130.10 sits on the post-split basis. The
derive stage's rule reads a quote prior close BELOW the published prior close as
"ex-distribution", so a **$11.8bn** issuer was published as a **-69.34% crash**. The bridge's
independent reading says **-8.02%**.

The rule's real gap: it only handled a REVERSE split (the quote prior close ABOVE the published
prior close). A forward split takes the quote prior close BELOW it, which is indistinguishable
from a distribution by that rule alone — and the two need opposite treatment: a distribution's
price change STANDS on the published basis (the drop is mechanical), while a split's price change
must be re-measured on the split-adjusted basis (the raw closes are not comparable at all).

**The split-event feed is not a sufficient detector.** Yahoo's `events=split` carried only
**five** of the session's six splits: **OPNW did an unreported 1-for-10 REVERSE split** (its
price went 0.4599 to 4.69 across the session) and the feed said nothing, because it carried only
OPNW's older 2026-09-29 split. A rule that trusts the feed will publish OPNW's move on the raw
basis and read it as a ~900% move.

**The detector that works is the RATIO, and it needs no new source.** The quote service's prior
close is SPLIT-ADJUSTED; the exchange's record and the vendor's bar are RAW. So a split shows up
as a clean scale ratio between them (2, 3, 1.5, 4, 5, 6.5, 7, 10, 12, 15, 17.5, 20, 30, 200 and
their reciprocals, matched within 2%), while a dividend moves the ratio by a few percent at
most — the two classes never collide. The 2026-12-07 run detected **7** splits by ratio
(6 with an event, OPNW without) and each was confirmed against the exchange's record.

### 2. The prior session's published close is wrong on 552 rows — adjudicate it against the exchange

**The prior session's file (2026-12-04) was built on the VENUE's `/info` settled print**, because
the exchange's consolidated table had not published that session's row at the fire hour — its own
Source health says so. On thin names that print disagrees with the exchange's own record:
**538 of the prior session's published closes are contradicted by more than 0.5%** (worst: GOVX
9.37 to 8.31, LSTA 14.64 to 16.25, IHT 0.8935 to 0.9798 — 11.3% on GOVX). Every one of the 552
rows the run re-anchored was corroborated by **the vendor's bar AND the quote service together**
(434 of them; the rest by one of the two) — the published prior close is the outlier, never the
exchange.

This is the **2026-11-23 NVDA repair** generalised, and it needs one thing the derive stage does
not have: **the prior session's consolidated record**. The derive stage could only adjudicate
against the quote service and the bar, so it mislabelled the gap rows `EX_DISTRIBUTION` (which
EXCLUDES them from the movers table and from the headline). **Pulling the prior session's
consolidated table is the fix**: it is the exchange's own record, it settles the question, and it
converts those rows to `PRIOR_CLOSE_SUPERSEDED` — measured on the corroborated close, with the
row saying that the prior session's file cannot reproduce it.

### The rule the run applied (per row, every step evidence-gated)

1. **A split intervened** -> anchor = the quote service's split-adjusted prior close; flag
   `SPLIT_ADJUSTED`. The exchange's RAW record is never the anchor for such a row — it is not
   comparable to today's post-split close. *(7 rows)*
2. **No split, and the exchange's record contradicts the published prior close by >0.5%, and the
   vendor's bar corroborates the exchange** -> anchor = the exchange's record; flag
   `PRIOR_CLOSE_SUPERSEDED`. *(531 rows)*
3. **No split, and the exchange CONFIRMS the published prior close** -> the published close
   stands. If the quote prior sits >0.5% below it, that is a genuine distribution: the price
   change stands on the published basis and the row is flagged `EX_DISTRIBUTION`. *(3,858 rows
   confirmed, 4 genuine distributions)*
4. **The exchange disagrees and NOTHING corroborates it** -> the value is left as published and
   the row is disclosed as unresolved. *(3 rows: DETX, DLPN, PRSO)*
5. **No exchange record** -> the derive stage's own value and flags stand untouched. *(460 rows)*

Every step re-derives `change_pct` AND `gap_pct` from the SAME anchor, so a gap and a change are
never measured against different sessions.

### What this run measured, and the numbers worth keeping

- **552 rows** carry `PRIOR_CLOSE_SUPERSEDED`; **9** carry `SPLIT_ADJUSTED`; **9** are genuine
  `EX_DISTRIBUTION` (down from 26 — the other 17 were mislabelled distributions whose published
  prior close the exchange contradicts).
- **372 rows had their published change % rewritten.**
- The **settle probe hit its 12-round bound** (763 symbols changed after pass 1, 0 venue moves),
  so the mandatory repair pass ran and moved **3,995 session bars** (1,148 closes, 2,847
  volume-only, **12 bars that had not arrived at all**) — the third consecutive session where the
  bar keeps ingesting for over an hour after the close.
- The **consolidated table served 0 of 4,859 records for this session** (re-probed at 17:37 ET
  and still absent), so the artifact ships on the venue's settled print and says so — exactly as
  the 2026-12-04 fire did.
- The gate passed **34/34** on the repaired artifact, and both files were verified byte-identical
  on `origin/main` through the **blob API** (not the contents API, which is CDN-cached).

### The transferable lesson

**A change % is only as good as the anchor it is measured against, and the archive's own prior
close is not automatically the right anchor.** The prior session's file can be wrong for a
reason that has nothing to do with this session — a corporate action, or a venue print that the
exchange's own record contradicts. The adjudication needs the **exchange's own record for the
prior session**, and it needs a **split detector that does not trust the split-event feed**.

**A rule that is applied without a source can misfire on the case it was never written for.**
The derive stage's split rule was written for a reverse split and silently misfiled a forward
split as a distribution — publishing a fictitious crash on a $11.8bn issuer. The discriminator
between "the price fell" and "the share count changed" is not the SIGN of the gap; it is the
RATIO between the split-adjusted and the raw prior close.

---

## 2026-12-15 — the venue stage must WAIT for the repair pass, and the wait is not optional

The 2026-12-15 fire exposed an **ordering hazard between stage 2b (the mandatory repair
re-pull) and stage 3 (the venue sweep)** that the published stage list does not guard.

**What happened.** The repair re-pull finished AFTER the venue stage was launched. The venue
stage read history_repaired.jsonl while the repair pass was still writing it, so the file did
not exist yet and the sweep died on FileNotFoundError. The pipeline then carried on and
**published a degenerate artifact**: build_eod_base.py and eod_derive.py both exited 0, the CSV
had all 32 columns and 4,846 rows, and every derived column was empty - NO_HISTORY on
**4,846 of 4,846 rows**, history_misses=4846, close_bar=0, range_bar=0, settle_confirmed=0,
settle_unconfirmed=4754.

**Why it is dangerous.** The failure is **shape-perfect**: a consumer reading by column
position sees a normal file, and only the empty derived columns and the flag census expose it.
Every stage reported success.

**The rule.** The repair pass writes history_repaired.jsonl and the venue stage reads it, so
the venue stage must be gated on the repair pass's **exit**, not on the settle loop's exit. The
sequence is: settle probe -> repair re-pull -> **venue sweep** -> patch -> consolidated -> base
-> derive. A run that chains the stages on a timer rather than on the predecessor's exit will
reproduce this.

**The re-run repaired it** (the artifact was rebuilt from the completed repair pass, re-gated
34/34, and published): universe 4,846 rows; 4,755 settled closes; settle evidence **2,521
CONFIRMED / 2,234 UNCONFIRMED / 91 NO_BAR**; the deepest probe round 13; the venue's settled
4:00 PM ET auction print was the close of record on **4,698** rows with **57** falling back to
the settled daily bar and **91** publishing no close.

**Two other measurements worth keeping.**

1. **The exchange's consolidated table had still not published the 2026-12-15 session row at
   the fire hour - for the THIRD consecutive fire.** A direct probe of the exchange's own
   historical table over a 7-day window returned rows only through **12/14**, and two full
   pulls resolved **0 of 4,846** records. The artifact therefore shipped on the venue's settled
   print and the close-basis string named it. The lag is consistent, not a one-off, and a run
   must probe the table before believing a pull of it.
2. **The probe hit its 12-round bound again**, with **726 symbols changed after pass 1** (715
   bar moves, **0** venue moves across 12 rounds - the venue's settled print did not move once)
   and the repair pass then moving **4,082 session bars** (1,135 closes, 2,947 volume-only, 11
   bars that had not arrived at all). The numeric formatter's regression holds: **99,194 of
   99,194** prior-session numeric strings re-format byte-for-byte, and today's 99,226 strings
   carry 0 mismatches.

**One disclosure the artifact carries that is worth re-reading.** **485 rows are flagged
PRIOR_CLOSE_SUPERSEDED**: the prior session's published close for them is contradicted by the
exchange's own record, so the change % is measured on the corroborated prior close and the
2026-12-14 file cannot reproduce it. That is the 2026-11-23 NVDA rule firing at scale - and it
means **the prior session's published file needs its own repair pass**, which today's artifact
names but deliberately does not perform (a silently rewritten prior file is a different
publication decision).

---

## 2026-12-21 - the Nasdaq venue was unreachable for the WHOLE session, and the bridge's market-recap feed replaced the 44-name sample

**Three Nasdaq paths died at once.** A single request to api.nasdaq.com returned an HTTP/2
stream INTERNAL_ERROR and the HTTP/1.1 retry timed out at 25 s with 0 bytes (the DNS name
resolves). The venue sweep resolved **0/4,865** settled prints in 328 s, the targeted day-range
pass resolved **0**, and the exchange's own consolidated historical table resolved **0/4,865**
records in 940 s - an **OUTAGE, not a missing session row** (the direct AAPL/INV/EVRL probe
timed out on every read). The run shipped on the vendor's settled daily bar, as on 2026-12-18.

**The mitigation is a UNIVERSE-scale corroboration, and it is cheap.** The bridge's
market-recap get_quotes serves the session close with an as_of settlement stamp and cross-checks
it against CNBC's own tape inside the bridge. Measured on this session: **122 calls at 40
symbols each covered the whole 4,865-name universe in ~75 s** (the pack caps at 40 symbols per
call - pass 200 and it answers "requested: 40"), 4,536 names resolved (329 of them preferred
classes the tape does not serve), 4,506 carried a 2026-12-21 stamp, and **against the 4,505
published closes the comparison was 4,474 within 0.05%, 31 within 0.5% and ZERO beyond 0.5%**
(worst 0.29%). On the volume the two agree to a median of 0.00%, but **109 rows differ by more
than 5%** and the bar prints MORE than the tape on all but one of them (TRTX 6,683,648 vs
1,405,257) - so rel_volume on those rows is measured against a session volume the tape does
not show. **The 12-18 run's 44-name sample is now a universe-wide measurement.**

**The proxy read explained a number the file would otherwise have gotten wrong.** SPY, IWM and
DIA's bridge prior closes match the archive's published prior closes EXACTLY; **QQQ (-0.174%)
and RSP (-0.375%) did not** - they went ex a distribution between the sessions, so their
published PRICE change understates the tape (QQQ raw +0.01% vs dividend-adjusted +0.19%; RSP
raw -0.12% vs +0.26%). That is published in the Market read's caveats instead of being left as
an unexplained gap.

**A PUBLISHER DEFECT, found and fixed.** build_eod_report.py publishes its SHORT-session caveat
whenever the median rel_volume falls below 85% of the prior session's - and the text asserts
"This was a SHORT session ... a 3.5-hour session divides into a 6.5-hour denominator". Today
was a FULL session (median rel_volume 0.86 against 1.46 on the prior session, a *volume*
difference, not a session-length one), so the artifact stated a FALSE close of record. The
short-session wording is now gated on the session's ACTUAL close time (--close-label), and a
full session gets the true statement: the gap is a volume comparison between two sessions, not
a liquidity signal. Fixed in the repo (build_eod_report.py, pushed with the Basic-auth
extraheader - Bearer gets a 401 on the git smart-HTTP endpoint), so the next fire picks it up
from the run-time fetch.

**The run's own numbers:** universe 4,865 rows (the vendor dropped CHMI, CHMI-P-A, CHMI-P-B
and MKTX outright); 4,833 settled closes; settle evidence **4,803 CONFIRMED / 30 UNCONFIRMED /
32 NO_BAR**; the deepest probe round 13 (the probe hit its 12-round bound with 384 symbols
changed after pass 1, and the repair pass then moved 3,264 session bars - 503 closes and 2,761
volume-only); the numeric formatter's regression holds at **98,872 of 98,872** prior numeric
strings byte-for-byte; gate **34/34**.

---

## 2026-12-22 (cron #20) — the market-recap tape's PRE-AUCTION stamp is a fake price conflict

Nasdaq was unreachable from the cron egress for the whole session: an atlas-wide sweep of
`api/quote/{SYM}/info` returned HTTP 000 (connection failed, 0 bytes) on **4,862 of 4,862**
symbols, and the exchange's own consolidated historical table resolved **0 of 4,862** records in
655 s. The run shipped on the vendor's settled daily bar, corroborated by the bridge's
market-recap tape — the same degraded shape as 2026-12-21.

**The tape comparison looked much worse than the day before, and the cause is a STAMP, not a
price.** On 2026-12-21 the bar and the tape agreed within 0.5% on every comparable row; on
2026-12-22 **215 of 4,419 comparable closes differ by more than 0.5%** (worst LVWR 14.6%) and
1,914 of 4,419 volumes differ by more than 5%. Split the comparison by the tape's own `as_of`:

| the tape row's own settlement stamp | rows | closes differ >0.5% | bar-vs-tape volume, median |
|---|---|---|---|
| `as_of` BEFORE 21:00Z (pre-auction) | 2,079 | **207 (10.0%)** | **+15.1%** |
| `as_of` at/after 21:00Z | 2,340 | **8 (0.3%)** | +1.2% |

**So on a pre-auction-stamped row the tape's `price` is the LAST CONTINUOUS-SESSION TRADE, and
its `volume` is missing the closing auction.** The published close is the auction print and the
tape is a pre-auction snapshot; both readings are internally consistent (the tape price equals
Yahoo's quote-service `regularMarketPrice`, which the 2026-11-09 note already calls a last-trade
quote and NOT the auction print). Adjudicated against Yahoo's 1-minute final bar — the archive's
own tie-breaker — the published close is CONFIRMED on **215 of 215** of the divergent rows, and
the ten worst were re-checked by hand against the live 1-minute chart.

=> **RULE: split the tape comparison by `as_of` against the auction stamp BEFORE calling a
disagreement a price conflict** (16:00 ET = 21:00Z on an EST date, 20:00Z on an EDT date).
Unsplit it reads as 215 broken closes; split it is 207 pre-auction rows plus 8 genuine outliers.
The same split drives `rel_volume`: on the pre-auction rows the session volume is measured
against a bar that exceeds the tape by a median 15%, so those rows' relative volume is measured
against a session volume the tape does not show.

Other run facts: universe 4,862 (prior 4,865 — `BOLD`, `CRIS`, `XPON` are absent from the
vendor's `general_info` altogether); settle 12 probe rounds plus the mandatory repair re-pull
(4,027 session bars changed: 1,109 closes, 2,918 volume-only, 11 newly arrived) -> 4,656
CONFIRMED / 97 UNCONFIRMED / 109 NO_BAR; 40 `EX_DISTRIBUTION`, 3 `PRIOR_CLOSE_SUPERSEDED`, 5
`SPLIT_ADJUSTED`; the universal formatter re-formats **100,564 of 100,564** of the prior
published file's numeric strings byte-for-byte.

**Published-script defect (local patch this run):** `fetch_eod_universe.py`'s `query()` returns
the parsed bridge body without checking that it is a LIST, so a bridge error envelope (a JSON
object) is iterated as a dict and the sweep dies with `TypeError: string indices must be
integers`. The fix is to treat a non-list body as a failed attempt and retry.

---

## 2026-12-24 — the Nasdaq venue was NEVER down: the CLIENT was (curl + a blocked User-Agent)

**The finding.** On 2026-12-21 and on 2026-12-23 this routine recorded `api.nasdaq.com` as
unreachable for the whole session ("HTTP 000, curl exit 92, connection failed with 0 bytes, on
4,862 of 4,862 symbols") and shipped the file on the vendor's settled daily bar instead of the
exchange's own auction print. Measured on the 2026-12-24 fire, **the endpoint answers HTTP 200**
- the failure was the TRANSPORT and the USER-AGENT, not the host.

| how the request was made | result (2026-12-24) |
|---|---|
| `curl` with the scripts' Chrome/120 UA | **exit 92** under HTTP/2, **exit 28** under HTTP/1.1, 0 bytes |
| `urllib` with the SAME Chrome/120 UA | **every request hangs to its timeout** (silent 20 s timeout, 0 bytes) |
| `urllib` with a plain `Mozilla/5.0` UA | **HTTP 200 in 0.1-0.6 s**, 38/38 sampled symbols ok |
| 16 concurrent plain-UA urllib requests | **16/16 ok in 0.8 s** - concurrency was never the limit |
| 48 concurrent plain-UA urllib requests | 48/48 ok in 1.5 s (the earlier 48/48 timeout was the Chrome UA) |

**What it cost.** Two sessions published a degraded close basis for no reason. On 2026-12-24 the
venue sweep returned **4,802 of 4,857 settled prints in 419 s** - the close of record was the
exchange's own 1:00 PM ET auction print again, with the vendor's daily bar demoted to the series
behind the derived columns.

**The fix (this commit).** `fetch_eod_venue.py` and `fetch_eod_settled.py` now pull Nasdaq over
`urllib` with a plain `Mozilla/5.0` User-Agent. The capability markers (`EOD_SETTLE_V1` /
`EOD_SETTLE_V2`) are unchanged, so the skill's run-time fetch ladder still accepts them.

**The rule, for the whole fleet.** *An "unreachable" verdict must be proved with a transport that
is known to work on that host.* `api.nasdaq.com` accepts a plain `Mozilla/5.0` UA, silently
blocks the `Chrome/120.0.0.0` UA, and drops HTTP/2 from this egress. Any routine that published
an "the Nasdaq origin is unreachable from the Cloud egress" claim (e.g. cron #08's 2026-12-24
note) should re-test with the plain UA before publishing it - and a transport failure must never
be reported as an endpoint outage.

**Also measured on the 2026-12-24 fire.**

- The exchange's consolidated historical table (`/api/quote/{SYM}/historical`) **is** reachable
  over urllib, but it had not yet published the session's row: the pull resolved **0 of 4,857**
  records, and a direct AAPL probe over a 2026-12-17..12-24 window returned rows only through
  12/23. The run therefore shipped on the venue's settled print and the Coverage table names
  the venue as the close basis (the 2026-12-04 rule, unchanged).
- **The session was a HALF SESSION.** The exchange's own stamp reads *"Closed at Dec 24, 2026
  1:00 PM ET"* on **4,801 of the 4,802** settled prints, and SPY's last 1-minute bar is stamped
  18:00Z (13:00 ET). Christmas Eve, a 3.5-hour session. The report carries the short-session
  `rel_volume` caveat: the median `rel_volume` is **0.32** against **0.65** on the prior full
  session - the session length, not liquidity.
- Universe 4,857 (prior 4,862; `BCCQ`, `BEPC`, `CABO`, `LVWR`, `RACC` are absent from the
  vendor's `general_info` altogether). The settle probe settled in **2 rounds** with 0 symbol
  changes after pass 1 - a half-day session settles hours before the 16:00 ET fire.
  **4,654 CONFIRMED / 192 UNCONFIRMED / 11 NO_BAR**; 48 `EX_DISTRIBUTION`,
  12 `PRIOR_CLOSE_SUPERSEDED`, 2 `SPLIT_ADJUSTED`; the gate passed 34/34.
- The bridge's universe-wide `market-recap` cross-read could **not** run: the Pipeworx BYO
  allowance for this egress was already exhausted ("Daily limit reached for the BYO key tier
  (200 tool calls/day)") after the vendor sweep spent 25 calls and 6 more cross-read calls
  succeeded. It is a third opinion, not a requirement - the venue print plus Yahoo's 1-minute
  final bar are the close of record and the independent reading.

## 2026-12-31 (cron #20) — the last session of the year: the consolidated table is absent AGAIN, EX_DISTRIBUTION explodes, and the settle tail does not settle

**The exchange's consolidated historical table had NOT published the session row at build time.** A
direct probe over AAPL/INV/EVRL/NVDA over a 2026-12-20..2027-01-05 window returned rows only
through **12/30**, and the full 4,866-symbol pull resolved **0 of 4,866 records in 652 s**. That is
the SECOND consecutive session with the same signature (2026-12-30 behaved identically), so the run
shipped on the venue's settled print and the Coverage table names the venue as the close basis.
**Probe the table directly before believing the pull** — the row can be absent (not mis-specified),
and "the exchange has not published it yet" is a fact about the fire hour, not an outage.

**`EX_DISTRIBUTION` explodes at year-end: 201 rows on 2026-12-31 against 60 on 2026-12-30.** The
December distribution wave is real (special and year-end dividends across the preferred and REIT
lines). Those rows are excluded from the movers table AND from the headline, so on a broad down day
the movers table carries far fewer names than the tape suggests — **the excluded count must be in
the caveats**, or a reader reads the short table as a quiet tape. The worst affected rows this
session were `BAC-P-L`, `USB-P-A`, `IIPR`, `EGP`, `ITW`.

**The settle tail does NOT settle faster at year-end.** The probe hit `--max-rounds 12` with **168
names still moving** (854 symbols changed after pass 1; venue polls 12/12 at final cadence 1). The
residue is published as it stands and the artifact says so. A year-end session is not easier to
settle than an ordinary one — the opposite of a half-day.

**The vendor's `country_iso='US'` universe carries ETFs, so its size moves for reasons that have
nothing to do with new listings.** The 2026-12-31 universe was 4,866 rows against 4,863 on
2026-12-30: **4 added (AMBX, AXMVV, EIGQ, FLEXV) and 1 removed (LGCY)**, and three of the four
additions are ETFs. The delta must still be published (section 7b of the skill spec), but it should
be read as a vendor change, not a market one.

Run facts: 4,861 of 4,866 rows carry a settled close; 4,738 CONFIRMED / 123 UNCONFIRMED / 5
NO_BAR; 12 settle rounds; the gate passed 34/34 and the settle-contract test passed 8/8. The
session was a FULL session — the venue's stamp reads *"Closed at Dec 31, 2026 4:00 PM ET"* on 4,827
of 4,827 settled prints.

**One delivery-mechanics note for the fleet (not specific to #20).** The run record's fields come
from TWO places: the artifact named by `--add` (the scan line + the front matter) and the shared
`$REPO_DIR/.window_check.env` (the fire date, stall, lag and run status). Two silent failures
follow. (1) Passing the **CSV** as `--add` leaves `scan_state`/`scan_line`/`front_matter_*` null
because a CSV has no scan line — **pass the narrative .md as `--add`**; the CSV still rides along
because the script stages the routine's whole output tree. (2) `.window_check.env` is ONE file per
sandbox, so **a sibling routine's fire overwrites it** (#05's 16:30 ET entry replaced #20's 16:00 ET
one before #20 pushed); the script guards against misattribution (`WC_NN != NN` ⇒ wipe the WC
fields), so the record silently loses `fire_date`/`stall_min`/`run_status` instead of inheriting
a neighbour's values. **Re-run `window_check.sh` with THIS routine's `--nn` immediately before
pushing.** A record already pushed wrong cannot be fixed by the push script (a byte-identical
artifact exits on "no change" BEFORE `write_run_record`): build a worktree from `origin/main`, write
the corrected JSON, commit, push with the Basic extraheader, and verify against the GitHub API
rather than a local ref — a `--depth 1` clone's tracking ref is stale.

