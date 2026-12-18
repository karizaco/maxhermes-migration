# IMPROVEMENTS - 2026-12-18: cron #19 - a stale CBOE option file would have published a fabricated implied move

- **Date:** 2026-12-18 (Friday)
- **Scope:** cron #19 (earnings-reminder-daily) - tools/earnings_reaction_stats.py (the reaction
  engine), tools/check_earnings_reminder_artifact.py (the gate), the skill spec and the shared
  prompt blocks.
- **Evidence base:** the 2026-12-18 06:00 ET fire - a thin session (16 calendar rows, 2 S&P 500
  names: CCL and DRI). Published artifact: earnings/2026-12-18-reminders.md in
  karizaco/minimax-cloud-outputs.
- **Status:** **no defect in the published artifact.** Every number in it was measured, the
  contract gate passed clean on the first publishable attempt, and the traps below were
  caught BEFORE publication. This document records the traps so the next fire does not have to
  rediscover them, and it records two mechanical fixes to the routine's own procedure.

---

## 1. The finding that mattered: CBOE's option chain is stale PER SYMBOL, and it fails SILENTLY

tools/earnings_reaction_stats.py computes the implied move from
cdn.cboe.com/api/global/delayed_quotes/options/<SYM>.json. On this fire that endpoint
answered **HTTP 200 with a full, well-formed, 606-contract payload** for DRI - and the payload
was **26 days old**:

| file | top-level timestamp | data.close | verdict |
|---|---|---|---|
| options/CCL.json | 2026-12-18 11:03:18 UTC | 29.34 | **fresh** - matches Yahoo's settled close |
| options/DRI.json | **2026-11-23 01:12:31 UTC** | **225.74** | **stale** - 2.4 percent away from DRI's real 231.51 close |
| quotes/DRI.json (sibling path, same minute) | 2026-12-18 01:04:41 UTC | 231.51 | **fresh** |
| options/FNV.json (control) | 2026-11-23 15:10:17 UTC | **233.81** | **not a quote for FNV at all** - FNV trades near 48 |
| options/ZS.json (control) | 2026-11-23 15:53:24 UTC | **229.12** | **not a quote for ZS at all** - ZS trades near 44 |

The FNV and ZS controls are the important part: **the stale files do not carry the requested
symbol's price - they carry a different instrument's price.** The symbol field inside the
payload still says DRI or FNV, and the JSON parses, and the HTTP status is 200. A fire that
trusted the endpoint would have published DRI's implied move as **8.25 percent** (from a chain
whose ATM straddle was 19.10 on a stale 225.74 underlying) instead of the true **4.29 percent**
- a published number nearly twice the truth, computed from October strikes.

**A cache-buster does not fix it.** ?x=1, ?_cb=random, Cache-Control: no-cache and a Pragma
header all returned the SAME 2026-11-23 payload. The staleness is in CBOE's own CDN object,
not in the egress proxy's cache. **Re-fetching the same URL is wasted time - switch source.**

### 1.1 The mandatory check, and where it belongs

The check is one line and it must run on **every** CBOE options pull, before any strike is read:

    j = json.load(open(path)); d = j["data"]
    print(j["timestamp"], d.get("symbol"), d.get("close"), d.get("last_trade_time"))

Compare the **top-level timestamp** with the fetch date, and compare data.close with an
independent settled close (the Yahoo chart's last daily bar, or the TradingView scanner's
close) before using any strike. A file whose underlying differs from the settled close by more
than a few tenths of a percent is stale, whatever its symbol field says.

**This is a source-health rule, not a per-name note.** It belongs in
cloud-prompts/_shared/PROMPT-BLOCKS.md (the fleet-wide source ladder) and in the CBOE section
of cloud-prompts/skills/earnings-reminder/SKILL.md - not only in this routine's prompt,
because every routine that reads an option chain hits the same trap.

### 1.2 The fallback that worked: Yahoo's option chain, validated by put-call parity

query1.finance.yahoo.com/v7/finance/options/<SYM> (with the usual cookie+crumb handshake)
answers with per-expiry calls and puts including strike, lastPrice, lastTradeDate, volume,
openInterest and expiration. Two measured facts:

- **Every bid and ask is 0.0 on this endpoint** - measured on DRI and on AAPL as a control, so
  it is the endpoint's behaviour, not a symbol problem. The mid must fall back to lastPrice.
  The lastTradeDate is still correct (DRI: 2026-12-17 15:59 ET), so the numbers are current
  even though the quotes are not.
- **Validate the chain with put-call parity before publishing it.** For an ATM strike,
  **C minus P must approximate S minus K**. Measured: DRI ATM 230 gave C 5.83 and P 4.10, so
  C minus P = 1.73 against S minus K = 231.51 minus 230 = 1.51 - it reconciles. CCL ATM 29.5
  gave C 0.75 and P 0.95, so C minus P = -0.20 against 29.34 minus 29.50 = -0.16 - it
  reconciles.

Parity is also what **proved the CBOE DRI file wrong**: its 230-strike put (11.10) sat far
ABOVE its call (8.00), the reverse of a normal ATM chain. A parity that does not reconcile
means the strikes are stale or mismatched and the implied move must not be published.

**The published artifact used CBOE for CCL (fresh file, live bid/ask) and Yahoo for DRI
(stale CBOE file), named both sources per row, and cross-checked Carnival's implied move at
5.52 percent (CBOE) against 5.79 percent (Yahoo) - a 0.27pp spread, noted in the artifact.**

### 1.3 The CBOE endpoint still needs its Referer

With a Referer of https://www.cboe.com/ the CDN answers 200 with a 360 KB payload; without it,
403 with a Cloudflare HTML page (which is not JSON, so a JSON parser fails loudly - this part
is safe). curl -L alone is not enough.

---

## 2. Nasdaq: the earnings-surprise API is hard-blocked, and the calendar API answers with the WRONG DATE

Two distinct Nasdaq failures, measured on this fire:

- **api.nasdaq.com/api/company/<SYM>/earnings-surprise - hard blocked.** Every attempt
  returned HTTP 429 or a connection reset (curl exit 000): plain, with a cookie jar, with
  http1.1, with an assetclass param, with a trailing slash. **The consequence is concrete:
  the helper cannot compute avg_abs_move_pct at all on this egress** - it returns
  avg_abs_move_unavailable for every name, because Nasdaq's table is where it gets the past
  report dates. The reaction engine silently produced **two roster rows with no reaction
  score**.
- **api.nasdaq.com/api/calendar/earnings?date=YYYY-MM-DD - answers HTTP 200 with the wrong
  date.** Asked for 2026-12-18, it returned asOf "Fri, Dec 11, 2026" and a 13-name
  **December 11** roster. **A status-only check publishes the wrong day.** Check asOf against
  the requested date and discard on mismatch.

### 2.1 The replacement that worked: SEC EDGAR 8-K Item 2.02 acceptance timestamps

data.sec.gov/submissions/CIK<10-digit>.json (contact-style User-Agent) lists recent filings
with dates. Filter form == "8-K" AND "2.02" in items: the **filing date is the report
date**, and the filing-index page's **Accepted timestamp is the release time in ET** - which
is exactly what the reaction window needs, and which no aggregator column provides.

Measured for both roster names:

| issuer | report dates (8-K Item 2.02) | acceptance times (ET) | window |
|---|---|---|---|
| CCL | 2026-09-29, 2026-06-23, 2026-03-27, 2025-12-19 | 09:16, 09:16, 09:18, 09:17 | BMO, close D-1 to close D |
| DRI | 2026-09-24, 2026-06-25, 2026-03-19, 2025-12-18 | 07:04, 07:05, 07:07, 07:07 | BMO, close D-1 to close D |

**Every acceptance time is before the 09:30 ET open**, so the BMO window is correct for both
names AND for all eight historical events - the release convention is proven, not assumed.

**This is a better source than the Nasdaq table it replaces:** it is issuer-owned, it carries
the release HOUR, and it distinguishes BMO from AMC. It should become the routine's PRIMARY
past-report-date source, with Nasdaq as the fallback when EDGAR does not carry the filing.

### 2.2 Issuer IR pages still 403 to scripted fetches

investor.darden.com answers 403 on both the release page and the newsroom;
carnivalcorp.com/news-releases 404s; web_fetch on the same hosts also failed. **The working
issuer-owned path is web_search on the issuer's own release title**, which surfaces the
PRNewswire text and the issuer page content:

- Darden (PRNewswire, 18 Nov 2026): "plans to release its fiscal 2027 second quarter financial
  results **before the market opens** on Friday, December 18, 2026", call at 8:30 a.m. ET.
- Carnival (PRNewswire, 9 Dec 2026): call Friday 18 December at 10:00 a.m. EST.

**Carnival's call is AFTER the open - the call time is not the release time.** The convention
must come from the SEC acceptance stamp, not from the call time. A reader who took "10:00
a.m. call" as "after-close print" would have published the wrong window.

### 2.3 Investing.com and MarketBeat are 403

The skill's "Investing.com / MarketBeat / Newsquawk for consensus revenue" leg is unavailable
from this egress, so revenue came from Yahoo earningsTrend for both names. The artifact says
so. **The general rule to preserve: a substituted source must be named, and two fields served
by the same vendor are not two independent sources.**

---

## 3. Two mechanical fixes to the routine's own procedure

### 3.1 The Pass B table needs its HEADER even when it has no rows

The gate resolves ticker_primary, venue_primary, us_peer and us_tradeable from the table
header. **With no table at all it reported four PASSB failures** - the section existed and was
prose-only. Publishing the empty header row plus a prose explanation underneath passes
cleanly (the checker reports "the non-US table is empty - there is no row to check").

This is a **gate-contract gap**, not a routine bug: the gate cannot tell "no candidates" from
"the table was never written". The fix belongs in the skill's ARTIFACT FORMAT CONTRACT
(section 2 must specify the header, and that zero rows is a legal state).

### 3.2 The v4 floor arithmetic must be RE-MEASURED, not copied

Measured on this fire: **us_population 5,456 = 4,876 below-band + 68 in-band + 409
at-or-above-floor + 103 no-cap.** The skill's documented 5,542 / 4,954 / 67 / 417 / 104 are
from an earlier measurement. The gate requires the four counts to sum to the population - it
does not require them to match the sample - so the sample must not be copied into the front
matter. (The scanner's own totalCount for a filter is the count; here the population comes
from the type-filtered universe pull, and the four buckets were computed from the same row set
so they reconcile by construction.)

---

## 4. What went RIGHT and should be preserved

- **The empty-roster fast path was NOT needed** - this was a two-name day with 16 calendar
  rows, and it was settled in a single calendar pass plus one date sweep. **9 scanner calls**
  and **4 calendar sources** for the whole run, against the skill's budget of 4 calendar
  fetches and one universe pull.
- **The TradingView universe pull was ONE call.** 10,217 rows, totalCount 10,217, union equals
  totalCount. The 15-market Pass B sweep was 15 POSTs but they ran as one script and are the
  documented completeness check, not a universe pull.
- **The date sweep found no false positives.** All 13 US names on the 2026-12-18 sweep are
  consistent with the EarningsWhispers calendar (8 names), and the two rosters agree on CCL
  and DRI. The calendar's *unconfirmed* items (OTLK, CUK, TKLF) are recorded as Rule B
  exclusions rather than published.
- **Rule A held.** 503 symbols from the Wikipedia wikitext with all three templates, control
  symbols BRK.B / GOOGL / GOOG / FOX / CBOE all present, and only the constituents table
  parsed (the file also contains a historical table region that must not be swept in).
- **Two roster names sat BELOW the $50B floor** (CCL $39.5B, DRI $26.2B) and still belong in
  the roster because index membership overrides the cap. Neither is a boundary_case - the
  marginal band is a cap between $50B and $50.5B. **A reader could easily misread "below the
  floor" as "should not be published"; the artifact says explicitly that they are in the
  roster because they are S&P 500 constituents.**

---

## 5. The procedure changes this document implies

1. **Skill spec** (cloud-prompts/skills/earnings-reminder/SKILL.md): add the CBOE freshness
   check and the Yahoo option-chain fallback with the parity test; make SEC EDGAR 8-K Item
   2.02 acceptance timestamps the PRIMARY past-report-date source; state that the Pass B table
   keeps its header when it has no rows; state that the floor's four counts are re-measured
   every fire.
2. **Shared prompt blocks** (cloud-prompts/_shared/PROMPT-BLOCKS.md): add the CBOE per-symbol
   staleness trap to the source ladder, and the Nasdaq calendar-API wrong-date trap next to
   the "check the BODY, not the status" rule.
3. **No cron_update and no redeploy.** The skill spec and the shared blocks are fetched at run
   time, so the next fire picks the fixes up with no schedule change and no byte drift.

## 6. Cross-references

- docs/CROSSCHECK-cron19-earnings-reminder.md - the earlier review of this routine.
- docs/IMPROVEMENTS-2026-11-18-cron08-intraday-extreme.md - the same class of finding in a
  neighbouring routine (a published value that a misread source would have corrupted).
- Agent memory topic earnings-calendar-data-path - the working data path for this routine; it
  is at its 30 KB cap, which is why this document, not memory, carries the detail.
