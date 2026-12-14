# IMPROVEMENTS — cron #05 `eod-international-daily` — 14 December 2026

Four findings from the 2026-12-14 fire. All four are data traps that would have produced a
wrong number or a wrong headline, and all four will recur on later fires.

## 1. Yahoo's index daily bar can carry a NULL close for the session that just closed

Measured 2026-12-14, 16:40 ET — four hours after Tokyo and Taipei closed.

`query1.finance.yahoo.com/v8/finance/chart/^N225?range=1mo&interval=1d` returned a bar stamped
`2026-12-14 00:00Z` with `"close": null`, and the same for `^TWII` (`2026-12-14 01:00Z`). The
bar EXISTS — the timestamp is right — but the close was not published. The same response's
`meta.regularMarketPrice` held the session close: **58,683.56** for the Nikkei (`regularMarketTime`
= 2026-12-14T06:05Z, the Tokyo close) and **37,028.17** for the TAIEX.

A pull that reads only the daily bars sees a **missing index**, not a lag, and the honest-looking
response is to drop the row. The rule this fire used, and the one to write into the spec:

- **A daily bar whose close is null is not a missing session.** Fall back to
  `meta.regularMarketPrice` when `meta.regularMarketTime` falls on the session date, and publish
  it with the meta field named in the source cell.
- **Cross-check it before publishing.** TradingView's `TVC:NI225` carried 58,683.34 (+1.94%)
  against Yahoo's 58,683.56 (+1.94%) — a 0.22-point, 0.0004% difference — and Kabutan's close
  report carried 58,683.56 with the +1,118.95-point change. Two independent readings, one number.
- The same null-bar shape hit `^OMXC20` harder: Yahoo carries only ONE bar for the OMX
  Copenhagen 20, so its prior close must come from the archive's own last published close
  (1,664.46 on 11 December), exactly as on 2026-12-11.

The Europe, Canada and Australia indices all carried a complete `2026-12-14` bar, so the null is
an Asian-session timing artefact, not a general Yahoo outage.

## 2. Yahoo's ASX daily bars are stamped one day EARLIER in UTC — confirmed again

The ASX opens at 23:00 UTC on the **previous** calendar day (10:00 AEDT), so Yahoo stamps the
session bar with the opening day. The bar labelled `2026-12-13 23:00Z` was the **14 December**
session (close 8,865.70); the bar labelled `2026-12-10 23:00Z` was the **11 December** session
(close 8,874.80), which is the prior close used in this artifact's ASX index row.

The failure mode is an off-by-one-day change on every ASX row. Market Index's evening wrap
carried the same 8,865.70 / -0.10%, and it is the second reading the row should name.

## 3. A halted session can still have an OFFICIAL close — and it is calculated, not traded

Athens, 2026-12-14: a data-transmission fault hit Euronext Athens from 15:07, trading was
stopped shortly before the scheduled 17:20 close, and the exchange announced that **closing
prices would be calculated on the VWAP for the day's trading** (euro2day, 17:58).

Three readings existed for the ATHEX general index:

| reading | level | change | source |
|---|---|---|---|
| venue + local press | 2,457.73 | -3.23% | eKathimerini's close report; tobrief/Investing's brief |
| third-party terminal | 2,421.90 | -4.64% | PDMA's market report (Bloomberg feed) |

The venue/press reading was published, because it is the exchange's own calculation and because
it agrees with the published median (-3.07%, 74 of 82 Greek names lower) while the Bloomberg
reading does not. The 36.17-point gap is published in the index row's source cell, not averaged
away — the same treatment the venue-official price rule gives a row-level conflict.

**So a halted market is NOT a closed market.** The session happened, it traded for most of the
day, and it has a close. It is the region-level `closed_regions` case that removes a region, and
it needs a CONFIRMED closure, not a halt.

## 4. The contract-adjustment rule needs a CASH DIVIDEND clause — Atresmedia, -16.75%

The skill's contract-adjustment section covers share consolidations and capital repayments
(TWSE:3714, ASX:CMW). It does not cover an ordinary **cash dividend**, and today's Spanish
broadcaster is the counterexample:

- Atresmedia (BME:A3M) closed EUR5.27, **-16.75%**, on a Friday close of EUR6.33.
- The company traded **ex a EUR0.83 gross dividend** on 14 December, approved by an extraordinary
  shareholders' meeting and combining ordinary results with the extraordinary gains from its
  Fever Labs divestment (sergioavilabolsa.com, 14 Dec).
- The dividend alone is 13.11% of the prior close; the share opened -14.69% at EUR5.40, and the
  dividend-adjusted change is about **-3.6%**, not -16.75%.

Published as a market move, this would have been the worst mover in Spain and a fabricated
headline. The row stayed in `eu-es.csv` with the source's own field and was excluded from the
mover table, the no-catalyst table and the headline, with the artefact disclosed in Caveats.

**The clause to add to the skill's contract-adjustment rule:** a move of the size that a cash
dividend would produce (the ex-date gap), where the `open` is consistent with the ex-price rather
than with a market move, is a corporate-action artefact. The check is the same as the skill's
existing one — the `open` column is the tell — and it now also covers cash dividends, not only
consolidations and capital repayments.

**How to detect it without guessing the dividend:** the ex-date is in the security's own
reference data (`stockanalysis.com` carries `Ex-Dividend Date` and the gross amount per share),
and the local financial press covers the ex-date on the morning it happens.
