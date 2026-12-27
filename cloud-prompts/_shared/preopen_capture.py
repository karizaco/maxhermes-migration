#!/usr/bin/env python3
"""
CAPTURE_SCRIPT_VERSION: 2026-12-02.2
# CAPTURE_SLOT_ANCHOR_V1 - the capability marker for the SLOT + PRICE ANCHOR: every
# row says which checkpoint wrote it and what its price is anchored to. The 09:50 slot
# runs after the scanner has rolled `close` to the live price, which FREEZES
# `premarket_change`/`premarket_close` at the 09:30 print - so the 09:50 tape's price
# is a 09:30 print and a reader who does not know that reads a stale price as a live
# one. Measured 2026-12-02: the checkpoint's checker refuses an artifact without
# these fields, so the procedure's fetch ladder must demand this marker.
# CAPTURE_ANCHOR_GUARD_V1 - the capability marker the procedure's fetch ladder demands,
# so a STALE copy (one with no market-closed guard) cannot win it.
# CAPTURE_ANCHOR_ROLL_V1 - the capability marker for the ROLL PROBE: the build that can
# tell a SHUT market from an OPEN one, instead of calling both of them "closed".
# CAPTURE_STALE_CAUSE_V1 - the declined capture NAMES WHY the anchor is stale (holiday,
# weekend, or a fire that ran after the session closed) instead of calling every stale
# anchor "the market is closed". Not demanded by the fetch ladder: it changes a reason
# string, not a gate.
# CAPTURE_EDGAR_FIRST_V1 - the capability marker for the SEGMENT-AWARE CATALYST PIPELINE:
# SEC EDGAR is consulted FIRST for the small-cap segment, the metered article leg is
# bounded by the provider's own stated budget, and a provider failure keeps its REASON.
#
# WHY THIS BUILD EXISTS. Measured 2026-11-26 08:30 ET: the checkpoint fired on
# THANKSGIVING, with the NYSE closed, and the capture wrote 379 records anyway. The
# scanner's pre-market columns keep their ANCHOR on the previous session's close when
# the market is shut, so every move on that tape was measured from the wrong base:
# 62% of the priced rows were wrong by more than a point, 15.3% had a FLIPPED SIGN, and
# the worst was off by 177 points (VWAV published at -5.84% against a true +171.84%).
# The band itself was an artifact of that stale base - 168 up / 951 DOWN, 85% decliners,
# where the documented band is roughly balanced.
#
# And the gate BLESSED it: the 2026-11-20.1 checker, run in tape mode against that
# tape and its board with the correct file names, PASSED all 179 of its checks. The
# checker verifies row shape, provenance, date windows and coverage - it had no notion
# of whether a MOVE was real, so a tape full of invented moves looked exactly like a
# clean one.
#
# So this build refuses to write a tape it cannot stand behind: it pulls the scanner's
# own `close` column in the SAME request it already makes, checks the anchor against it,
# and fails closed with a marker when the two disagree.
preopen_capture.py — write the pre-open catalyst tape.

WHY THIS EXISTS
---------------
A 15:50 ET digest can see where a stock IS, not where it came from, and not the
catalyst as it was understood at the open. This script records that: for each name
moving pre-market or at the open, WHO moved, WHAT moved it, and WHEN the news broke.

FIVE CALLS, FIVE JOBS
--------------------
  1. trending_symbols      (stocktwits pack)  -> candidates + a natural-language
      reason + a timestamp for each. This is the retail/WSB/X-chatter signal and
      it is LIVE: the summary carries its own `summary_at` stamp.
  2. top_movers gainers   (market-recap pack) -> GROUND TRUTH price, %chg, volume.
  3. top_movers losers    (market-recap pack) -> the SAME ground truth for the other
      DIRECTION. The two calls are DISJOINT halves of one movers scan (a name cannot
      be both a top gainer and a top loser), so merging them can never put two prices
      on one record. A gainers-only scan is not a pre-open tape: on 2026-11-09 it
      missed IRTC -30.7%, DKNG -21.3% and AXON -18.2%, the day's worst decliners.
THE CATALYST PIPELINE - ARTICLE FIRST, THEN THE ROUTER, BOTH IN PARALLEL
-------------------------------------------------------------------------
  4. polygon_io_news      (polygon-io pack)   -> THE CATALYST, consulted FIRST.
      It answers in 0.21-0.24s with the publication stamp AND the article URL,
      and it is consulted before the router because it is 60-100x cheaper and
      more reliable at the one thing the router cannot do: say WHEN. Measured
      2026-11-13: the direct feed returned a dated article for 6 of 8 large
      names while the router's own polygon path errored on 4 of the same 8.
      The published article is the provider's NEWEST, so its stamp IS the
      provider's freshest stamp - the ARWR/NOVT defect cannot arise here.
  5. ask_pipeworx_grounded (market-recap pack) -> a per-name catalyst with
      evidence and confidence, spent ONLY on a name the feed could not date.

  Both phases run in PARALLEL: measured 2026-11-13, 8 concurrent grounded calls
  took 20.19s against 101.77s serial, with no rate limiting. The sequential
  calls had been ~264s of the capture's 270s - 98% of its wall clock.

  A row's confidence is `low` unless a DATED, in-window, checkable catalyst
  raises it; a retail-chatter reason can never earn more than `low`. A cause
  whose direction contradicts the move is demoted and flagged `sign_conflict`.

The grounded-call budget is spent on the biggest movers by |%|, in BOTH directions:
ranking by change_pct instead would put every decliner behind every gainer and the
worst pre-open loser would never get a catalyst.

**Prices always come from calls 2 and 3.** Calls 1, 4 and 5 explain; they never price.
A percentage that disagrees with the movers scan by more than 2pp is marked
`unverified`.

THE CANDIDATE SOURCE - WHY THE BAND EXISTS
------------------------------------------
The tape's candidates used to come from Yahoo's `top_movers`, which is a PREDEFINED
SCREENER over the LAST COMPLETED REGULAR SESSION. Before the open, that session is
YESTERDAY: so the tape named yesterday's movers, and the brief's screen - which is
TODAY's pre-market movers - barely intersected it.

Measured on the 2026-11-10 fire: the 08:30 checkpoint carried **49 rows** and covered
**6 of the 50 names the brief published**. On 2026-11-12 the 08:30 tape covered **21 of
693** screen names (3.0%) and **9 of 21** actionable names. A tape that cannot see
today's movers cannot serve a brief about today's movers.

So the candidate source is now the **CURRENT session's pre-market band**: every US stock
trading more than +/-2.5% pre-market, pulled from the TradingView scanner in TWO
DISJOINT halves (the gainers and the decliners, exactly like the movers scan's two
halves). The band IS today's tape, so the names the brief publishes are the names the
tape carries. Measured on 2026-11-12 at 09:04 ET the band held 693 names; at 08:30 ET
it held ~380, and the tape now carries every one of them that cleared the floor.

The `top_movers` scan is NOT removed: it still supplies the previous session's movers,
which is where a name that is being watched BEFORE it gaps comes from, and the checker
(`tools/check_preopen_checkpoint.py`) asserts that the losers half is scanned too.

THE PRE-MARKET PRINT - WHY CALL 6 EXISTS
-----------------------------------------
Calls 2 and 3 (top_movers) are Yahoo's PREDEFINED SCREENER over the last COMPLETED
REGULAR SESSION. Before the open, that session is the PREVIOUS day, so those calls
returned FRIDAY's movers with FRIDAY's closes, and the tape published them as if they
were this morning's pre-market.

Measured on the 2026-11-09 08:30 tape: 14 of 14 testable priced rows were EXACTLY the
previous session's close and the previous session's move (IRTC -30.70% at 90.22, from
130.19 on Nov 5 to 90.22 on Nov 6). TradingView's own pre-market for IRTC that morning
was +0.86% at 91.00. The tape was reporting Friday's move as if it were Monday's
pre-market, and the 2026-11-09 commit that "fixed" the tape then read its own output as
Monday's decliners.

So call 6 asks the TRADINGVIEW SCANNER for the CURRENT session's pre-market print
(`premarket_change` / `premarket_close`) for the names the tape carries, and the tape's
`pct` and `price` come from THAT. The movers scan (calls 2 and 3) still decides WHICH
names are on the tape; the scanner supplies the number that belongs to the session the
tape is about.

Two rules follow, and both are about not inventing a number:
  * A name the scanner does not carry has NO pre-market print. It keeps `pct`/`price`
    NULL and is published as a narrative row (`src: stocktwits`), exactly like a
    trending-only name. It DID NOT trade pre-market, and that is the honest result.
  * The grounded-call budget is spent on the biggest movers by THIS session's |%|, not
    by the previous session's. Otherwise the budget would buy catalysts for yesterday's
    movers and today's would never get one.

The tape's row shape is a CONTRACT with cron #17, so this changes no key: `pct` and
`price` are populated from the scanner instead of the movers scan, and nothing else about
a row changes.

THE STALENESS GATE - WHY THIS FILE NOW CARRIES A DATE
-----------------------------------------------------
A catalyst without a date is a claim with nothing behind it. Measured on the
2026-11-09 09:50 checkpoint, ARWR (-16.59%) carried the 2026-01-06 press release
"Arrowhead announced significant positive interim trial results ... with stock
surging 17.81% to a new 52-week high" - a story about the opposite move, from ten
months earlier - and the board printed "09:53:48" in its **When it broke** column,
because that column fell back to the CAPTURE clock. The board therefore asserted,
in a column whose whole job is to say when the news broke, that a January press
release broke forty minutes ago.

So every catalyst is now DATED (call 5) and dated catalysts are AGE-CHECKED:

  * `news_date` - the article's `published_utc`, ISO-8601, or null if no date could
    be resolved. The board prints it; it never invents one.
  * `news_url`  - the article the catalyst came from, so the claim is checkable.
  * A catalyst whose newest dated evidence for that company is older than
    CATALYST_MAX_AGE_DAYS is DROPPED: `why` goes to null, the row reverts to
    `src: scanner` (its price, and nothing else) and the name is listed in the run's
    stale-dropped report. A cause that cannot be today's news is not a cause.
  * A catalyst whose date cannot be resolved is KEPT but demoted to `conf: low`
    with `news_date: null`, and the board shows an em-dash rather than a clock. An
    undated cause is a weaker claim, not a false one.

Both rules are checked by tools/check_preopen_checkpoint.py, and the ARWR case
itself is a fault-injection case in tools/test_preopen_checkpoint_contract.py.

THE MOVER COVERAGE FLOOR - THE BOARD HAS TO SAY HOW MUCH OF WHAT IT PUBLISHES IT EXPLAINED
---------------------------------------------------------------------------------
The tape priced the movers and explained almost none of them, and nothing said so.
Measured on Friday 2026-11-13: the 08:30 checkpoint wrote 164 records and only 16
carried a catalyst (9.8%); the 09:50 checkpoint wrote 218 records and only 20 carried
one (9.2%). LFTO (+25.07% on a Q3 beat) and SBC (+9.6% on a Q3 print and an 8-K) sat
on the tape with `why: null`, `conf: "low"` and `news_date: null`. A tape that is 90%
unexplained reads exactly like a tape that found no news.

So the capture MEASURES THE COVERAGE OF THE MOVERS THE BOARD PUBLISHES - the rows
the reader actually reads - prints it, and counts ONE error when that number falls
below the floor (30%). The board renders the same measurement and raises the DEGRADED
banner; the reply carries a `degraded:` line. The floor changes how the result is
LABELLED, never whether the tape is produced.

The WHOLE-TAPE coverage is still measured and published, as CONTEXT: it says how much
of a 130-220 row band was explained, which is a fact about the BAND's width, not about
the board on the desk. It is NOT the gated number.

xAI / Grok is OPTIONAL. The xAI chat API no longer serves live search
(`search_parameters` returns HTTP 410 "Live search is deprecated"), and the
Agent Tools API that replaces it is not enabled on most keys. Pipeworx does the
job without it. If XAI_API_KEY is set AND `XAI_MODEL` names a model that answers
without search, its output is added as a second opinion at `conf: medium`.

USAGE
  preopen_capture.py                        # today, this checkpoint, default path
  preopen_capture.py --date 2026-11-03 --checkpoint 0830 --out /tmp/tape.jsonl
  preopen_capture.py --dry-run              # print, do not write

EXIT CODES
  0 = tape written (or correctly skipped: no key)
  1 = a source failed outright
  2 = usage error
"""

import argparse
import concurrent.futures as _cf
import datetime
import html as html_mod
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

GATEWAY = "https://gateway.pipeworx.io"
PACK_MARKET = "market-recap"
PACK_STOCKTWITS = "stocktwits"
# The article feed. It is a SEPARATE pack from market-recap: the grounded router uses
# polygon_io_news internally and returns a SUMMARY of an article with no date and no
# URL, so the router alone cannot tell a January press release from a this-morning
# one. Calling the provider directly is what gives every catalyst a real
# `published_utc`. (The pack is not listed in market-recap's tools/list; it is
# reachable through the same gateway and through discover_tools.)
PACK_POLYGON = "polygon-io"
CAT_PATTERNS = [
    ("acquisition", r"\bacquir|acquisition|merger|to buy|takeover|buyout|definitive agreement"),
    ("fda", r"\bfda|approval|approved|cleared by the fda|priority review|breakthrough therapy"),
    ("trial", r"\bphase\s*[123]|clinical trial|trial results|pivotal|data readout"),
    ("earnings", r"\bearnings|q[1-4]\b|beat|missed|results|revenue|eps"),
    ("guidance", r"\bguidance|outlook|forecast|raises? (its )?full|lowers? (its )?full"),
    ("guidance-cut", r"\bcut(?:s)? (its )?(guidance|outlook)|withdraws? guidance"),
    ("offering", r"\boffering|at-the-market|atm\b|shelf|raise[s]? capital|\bupload\b"),
    ("halt", r"\bhalt|luld|trading halt|resum"),
    ("downgrade", r"\bdowngrade|lowers? (its )?price target|cuts? (its )?price target"),
    ("dividend", r"\bdividend|buyback|repurchase"),
    ("spin", r"\bspin-?off|spinout|stake sale"),
    ("listing", r"\bdelist|listing standard|continued listing|nasdaq deficiency|"
                r"stock exchange compliance|listing rule"),
]
CAT_VOCAB = {"acquisition", "merger", "earnings", "guidance", "fda", "trial", "offering",
             "halt", "downgrade", "guidance-cut", "spin", "dividend", "listing", "other"}
DISAGREE_PP = 2.0
# Liquidity floor, mirroring the skill's own open-slot floor. Without it the movers scan
# returns 600+ rows dominated by sub-$1 shells that genuinely moved hundreds of percent
# (measured 2026-11-06: NEXR +742% at $2.01, RCT +68% at $0.0505, SITC -83% at $0.61).
MIN_PRICE = 1.0
MIN_DOLLAR_VOL = 1_000_000
# The floor on a name that HAS a pre-market print is NOT a price floor and NOT the
# movers scan's dollar volume: it is the SIZE OF THE PRINT, in SHARES. A pre-market
# print of fewer than 25,000 shares is one seller, not a market, and it is dropped
# from the tape.
#
# SHARES, and not a dollar notional, for two reasons. First, a share count is MONOTONE
# in time: a name that has printed 25,000 shares by 08:30 has printed more by 09:22,
# so the floor never excludes a name that later qualifies (a notional floor is not:
# the price can fall under it). Second, it is the SAME instrument and the SAME number
# as cron #25's fourth gate leg, so the tape and the brief that reads it speak one
# language: below 25,000 pre-market shares is a quote, not a market.
#
# Measured on the 2026-11-12 screen at 09:04 ET: a $100K pre-market-notional floor
# keeps 251 of 693 names and the floor's purpose is visible in what it removes
# (VECA $28.6K, OPRX $15.8K, DSS $0.2K - quote prints) and in what it KEEPS:
# PARA, whose pre-market print was $48.96M, and PSFE at $358,898.
#
# The floor is deliberately NOT a $1 price floor either. The old one was, and it
# deleted the day's most violent prints for being cheap: PARA +79%, ICMB +57%,
# CENN +38% - all real money on a low-priced share - which is exactly what cron
# #25's below-the-floor watchlist exists to publish. Measured on the 2026-11-13 band
# at 07:57 ET: the $100K-notional floor kept 72 of 458 names and DROPPED CRIS
# (-10.6% on 39,053 shares, $19,956) - a real mover on a cheap share, and one of the
# names cron #25 has to publish. The 25,000-SHARE floor keeps 118 of the same 458 and
# keeps CRIS.
MIN_PM_SHARES = 25_000
# The pre-market band: +/-2.5%. Historically the tape was a "+/-3% snapshot" (678 rows
# on 2026-11-04) and then a "+/-2.5% movers-sorted snapshot" (849 rows on 2026-11-06),
# and 2.5% is the width that keeps the day's biggest movers inside the tape.
BAND_PCT = 2.5
# How old a catalyst may be and still be allowed to explain today's move.
#
# FOUR DAYS, and not one: the 08:30 checkpoint on a MONDAY has to reach Friday's and
# the weekend's news, or every Monday board would look like a quiet one.
#
# The gate exists because a cause that cannot be today's news is not a cause.
# Measured 2026-11-09: ARWR fell 16.6% and the router attached Arrowhead's
# 2026-01-06 obesity press release ("stock surging 17.81% to a new 52-week high") as
# the reason, at `conf: high`. The provider's newest dated evidence for ARWR that
# day was 2026-09-30, so a four-day window rejects the claim; the honest tape row is
# the price with no catalyst.
CATALYST_MAX_AGE_DAYS = 4

# ---------------------------------------------------------------------------
# THE ANCHOR - IS THE SCANNER'S PRE-MARKET SESSION LIVE?
# ---------------------------------------------------------------------------
# TradingView's `premarket_change` is measured against the PREVIOUS close, and the
# scanner's `close` column IS that previous close while a pre-market session is
# running. So on a live pre-market session:
#
#     premarket_close / (1 + premarket_change/100)  ==  close
#
# and the tape's own numbers can be checked against the scanner's own `close` without
# a second source and without a calendar.
#
# When the market is SHUT, the scanner does not roll the pre-market session forward:
# it keeps serving the PREVIOUS session's anchor, so the implied reference stays one
# session behind the `close` column it publishes alongside it. Measured 2026-11-26
# (Thanksgiving): 242 of 242 tickers shared the 2026-11-25 tape's implied reference -
# the 2026-11-24 close - while the last completed session had closed at the 2026-11-25
# price. Validated on a LIVE session (2026-11-25): 14 of 14 tickers matched
# close(2026-11-24) exactly, and 0 of 14 matched close(2026-11-25).
#
# The invariant is definitional, not heuristic, so it needs no holiday calendar and it
# catches an UNPLANNED closure, a half-day roll and a scanner anomaly alike - all the
# days a calendar calls "trading".
#
# The TOLERANCE absorbs the provider's rounding: the implied reference is rebuilt from
# a rounded percentage, so it is compared relatively, not exactly.
ANCHOR_TOLERANCE = 0.005
# The share of priced rows that must agree with the scanner's `close`. On a live
# session it is ~100%; on a stale anchor it is ~0%. 90% is far from both.
ANCHOR_MATCH_FLOOR = 0.90
# Below this many priced rows the sample cannot decide anything, so the capture does
# NOT trip: a thin band on a quiet pre-market must not be read as a closed market.
ANCHOR_MIN_SAMPLE = 25

# ---------------------------------------------------------------------------
# THE ROLL PROBE - IS THE SCANNER'S `close` A LIVE PRICE OR A SETTLED CLOSE?
# ---------------------------------------------------------------------------
# THE ANCHOR INVARIANT ABOVE IS INSTANT-BOUND, AND ONE OF THIS ROUTINE'S SLOTS SITS PAST
# THAT INSTANT.
#
# The invariant holds while the PRE-MARKET session is live, because then the scanner's
# `close` column IS the previous close. At the 09:30 ET OPEN the scanner ROLLS that
# column: `close` becomes the LIVE regular-session price, while `premarket_change` and
# `premarket_close` FREEZE at their last pre-open values. Measured 2026-11-27 09:50 ET,
# two scanner pulls 45s apart: UFG's `close` went 2.9612 -> 2.9099 and AAPL's
# 356.7617 -> 356.79, while the implied reference stayed frozen and CORRECT (UFG 1.72,
# POM 1.61, MNDR 0.5048 - byte-identical to the 08:30 tape's `ref_close`).
#
# So the guard fired on a LIVE market and called it "closed": 100 of 1142 priced rows
# matched (8.8% against a 90% floor). The 09:50 slot is scheduled `50 9 * * 1-5` ET - TWENTY
# MINUTES AFTER THE OPEN - so the guard could not pass for it on any regular weekday. It
# was dead from the 2026-11-26.1 build onward; 2026-11-26 was masked by Thanksgiving, so
# 2026-11-27 was the first weekday it bit.
#
# THE DISCRIMINATOR IS PHYSICAL, NOT A CALENDAR: a SETTLED close does not move, and a LIVE
# price does. Measured on the closed market (2026-11-28, a Saturday): 0 of 40 sampled
# names changed their `close` or their `volume` in 45 seconds. On the live session
# (2026-11-27 09:50 ET) 4 of 4 moved in 45 seconds, and the regular session's `volume`
# accumulates every second, which no settled figure ever does.
#
# So when the anchor disagrees, the capture asks the scanner ITSELF whether the session
# rolled, using two samples it takes itself: a settled market answers "nothing moved",
# and an open one answers "it is moving". A market that is shut is STILL REFUSED - the
# probe only decides WHICH of the two wrong-looking states the capture is in.
ROLL_PROBE_SAMPLE = 60      # names sampled from the band for the probe
ROLL_PROBE_DELAY_S = 45     # seconds between the two samples
# How many of the sample must show movement before the capture calls the session LIVE.
# A settled close does not move at all, so the floor is set high enough that a single
# scanner correction or a rounding change cannot carry a SHUT market through it.
ROLL_PROBE_MIN_LIVE = 2
ROLL_PROBE_MIN_RATIO = 0.10

# ---------------------------------------------------------------------------
# THE MOVER COVERAGE FLOOR - HOW MUCH OF WHAT THE READER READS DID WE EXPLAIN?
# ---------------------------------------------------------------------------
# The tape's whole job is WHO / WHAT / WHEN for every name materially moving
# pre-market, and the READER does not read 164 tape records. The reader reads the
# board's top-movers table - the 15 rows the digest publishes, the rows the trader
# acts on before the open.
#
# Measured on Friday 2026-11-13 it did NOT do that job: the 08:30 checkpoint wrote
# 164 records and only 16 carried a catalyst (9.8%), and the 09:50 checkpoint wrote
# 218 records and only 20 carried one (9.2%). LFTO (+25.07% on a Q3 beat) and SBC
# (+9.6% on a Q3 print and an 8-K) both sat on the tape with `cat: "other"`,
# `why: null`, `conf: "low"` and `news_date: null` - and NOTHING in the artifact or
# in the reply said so. A tape that is 90% unexplained reads exactly like a tape
# that found no news, which is a SILENT failure.
#
# So the capture MEASURES THE COVERAGE OF THE MOVERS IT PUBLISHES:
#
#   mover_coverage = (published movers carrying a catalyst) / (published movers)
#
# where the published movers are the rows of the digest's top-movers table that
# carry a pre-market price (a row with no price is a catalyst without a move, and
# the board says so in its own footer). The WHOLE-TAPE coverage is measured too and
# travels with it as CONTEXT - never as the gate.
#
# THE FLOOR IS 30%, AND IT IS REACHABLE against the measured answer rate:
#
#   a 15-row movers table needs ceil(0.30 x 15) = 5 explained movers
#   (4/15 = 26.7% is below the floor; 5/15 = 33.3% clears it)
# MEASURED on 2026-11-13: 4/15 (27%) at 08:30 and 6/15 (40%) at 09:50 - the floor
# sits between the two real checkpoints, so it fires when the provider answered for
# too few of the movers the board shows and stays quiet when it answered for enough.
#
# The catalyst pool IS the budget (`--top`, 20 in the procedure), and the pool is
# ranked by |%| - the SAME ranking the table is published in - so the pool (20) is
# WIDER than the table (15). A run whose budget lands on the movers the board
# publishes can explain up to 15 of them, and 8 of 15 clears the floor with room to
# spare. A gate that can never be cleared is not a gate: it is a ratchet, and a
# ratchet that fires on every checkpoint trains the reader to ignore the label.
#
# Read the arithmetic before the verdict. On Friday 2026-11-13 the pool WAS spent on
# the movers the board publishes - the pool is the top 20 by |%| and the table is the
# top 15 - and only 4 of the 15 (08:30) and 6 of the 15 (09:50) came back with a
# cause, because the provider held no in-window article for the rest and the router
# refused them. So Friday's failure is a PROVIDER-ANSWER failure, not a budget
# failure, and the board now says which: "4 of the 15 movers on this board carry a
# cause". Widening the catalyst pool is a SPEND decision for the fleet (every
# article call is metered - 200 credits, measured 2026-11-13) and it was NOT taken.
#
# THE FLOOR NEVER SUPPRESSES THE CHECKPOINT. The tape and the board are written
# either way; the floor changes how the result is LABELLED, never whether it is
# produced. A capture that FAILED is a different failure and keeps its own path
# (the errors ledger, the credit recogniser).
MOVER_COVERAGE_FLOOR = 0.30
# THE MOVERS TABLE - how many rows the digest publishes, and therefore how many
# rows the gated metric is measured over. It is the renderer's TOP_N, and the
# checker asserts that the two agree: a table of 15 and a table of 20 are different
# denominators, and a floor measured against one and published against the other is
# arithmetic that cannot be checked.
MOVERS_TABLE_N = 15

# ---------------------------------------------------------------------------
# THE CATALYST PIPELINE - ARTICLE FIRST, THEN THE ROUTER, BOTH IN PARALLEL
# ---------------------------------------------------------------------------
# Measured 2026-11-13 (the 2026-11-13 09:50 checkpoint): the SEQUENTIAL grounded
# calls were ~264s of the capture's 270s - 98% of it - while the four feed calls
# took 2.6s. And the two paths are not equally good:
#
#   * the ARTICLE feed (polygon_io_news) costs 0.21-0.24s per name and answers
#     DIRECTLY: measured 2026-11-13 at 22:49 ET, 6 of 8 large names returned a
#     dated article from the feed;
#   * the ROUTER (ask_pipeworx_grounded) costs 15s when it answers and 21s when
#     it REFUSES - and its own polygon path returned `tool_error` on 4 of the
#     same 8 names the direct feed served. The useless path is the slow one.
#
# So the feed goes FIRST and the router only spends a call on a name the feed
# could not date. The router's 15-25s is then spent on the names that actually
# need it (a press release the feed missed), instead of on a name that was
# going to refuse anyway.
#
# PARALLELISM is safe at this width: measured 8 concurrent grounded calls in
# 20.19s against 101.77s serial - 5.0x - with no rate limiting and no HTTP
# failure (the `tool_error`/`not_in_source` values are the router's own
# refusals, identical to its serial behaviour). 8 concurrent article fetches
# took 1.98s against 14.80s serial.
CATALYST_WORKERS = 8

# THE SEGMENT-AWARE CATALYST PIPELINE (2026-11-30).
#
# THE SEGMENT CUT. The same $50M cut the board's size split already uses. Below it the
# news vendor's ticker index is a HOLE and SEC EDGAR is free, dated and checkable:
# measured 2026-11-30, CBIO's newest article was 2026-07-30, AEHL's 2026-07-06,
# MNDR's 2026-05-06 and ZYN had none at all - so the metered leg could not have dated
# them however healthy it was, while EDGAR dated three of the board's movers for free.
EDGAR_FIRST_CAP = 50_000_000
# THE METERED LEG'S BOUNDS. The article feed costs 200 credits a name and runs on a
# SHARED key: its own schema says "5 requests per minute across all callers", and every
# answer carries `_meta.rateLimit` (measured 2026-11-30 15:35 UTC: limit 200, remaining
# 43, resetAt 2026-12-01). The capture now BOUNDS the leg instead of discovering the
# wall: at most ARTICLE_BUDGET names, and not one at all when the provider has told us
# its budget is spent. EDGAR-first shrinks the pool that reaches this leg, so the bound
# costs reach rather than granting it.
ARTICLE_BUDGET = 8
# The calls the capture keeps in hand for the provider's other callers - the 09:50
# checkpoint and anything else sharing the key.
ARTICLE_BUDGET_RESERVE = 3
# The metered leg runs NARROWER than the rest of the pipeline. Measured 2026-11-17:
# "8 concurrent article fetches took 1.98s against 14.80s serial" - the width buys
# seconds, and the seconds are not worth a 4x burst against a shared key.
ARTICLE_WORKERS = 4
# HOW MANY TIMES THE GROUNDED ROUTER IS ASKED FOR ONE NAME.
#
# THE RETRY BELONGS HERE, NOT ON THE ARTICLE FEED. Measured 2026-11-17 06:5x ET,
# on the eight largest movers the 2026-11-16 08:30 checkpoint could not explain:
# the router answered 4 of 5 calls for AKAN (confidence 0.85-0.95) and 3 of 5 for
# GP (0.95) when it was called ONE AT A TIME - so the capability was there and the
# capture never used it, because `call_grounded` made exactly ONE call.
# Per-call success 60-80% => P(explain in one call) 60-80%, in three 94-99%.
#
# THE ARITHMETIC OF THE TWO CALLS. The router is ~$0.02 a call after the daily
# free allowance; the article feed is 200 CREDITS a call. The script retried the
# EXPENSIVE call three times and gave the cheap one a single shot - so a name the
# feed could not date had one chance at a $0.02 answer and three chances at a
# 200-credit index lookup that, for a nano-cap, answers with articles from 2024.
#
# The failure is INTERMITTENT, not permanent: the same ticker answers on call 1
# and refuses on call 2 with the SAME question. The retry is therefore on the
# TRANSPORT class only - a call that produced no usable answer is asked again.
# A call that DID answer is never asked again: if our own filters then blank the
# answer (it restates the price move, or it is a filing index entry), that is a
# quality decision and retrying until one passes would be fishing.
ROUTER_ATTEMPTS = 3
# How many names are put in contention for a catalyst at all. The pool is the
# cheapest pass - one article fetch each - so it can be wider than the router
# budget; the router budget stays `top_n` and is spent only on pool names the
# feed could not date.
# The pool IS the budget: one article call per name that can earn a cause. It is
# NOT wider than that, because every article call is a metered provider call
# (200 credits each, measured 2026-11-13) and the wallet is finite - a pool twice
# the budget would double the checkpoint's provider spend for names that never
# reach the board.
CATALYST_POOL_MULT = 1

# ---------------------------------------------------------------------------
# THE SIGN PROBE - does the catalyst's direction agree with the move's?
# ---------------------------------------------------------------------------
# A positive story on a negative row is the ARWR defect in a new costume: on
# 2026-11-12 DGII (-20.50%) carried "Digi International beat Q4 2026 earnings
# expectations with $0.78 EPS versus consensus of $0.76" at `conf: high` WITH a
# date. The price was right (the regular session closed -11.72%), so the stock
# did fall - but the cause published on the tape does not explain the fall, and
# cron #17 reads this text at 15:50 as THE reason.
#
# The probe counts direction words in the catalyst and compares the SIGN of the
# score with the sign of the move. A margin is required, because a story can
# carry both directions ("sold off despite a strong beat"): a score of zero or
# one is no evidence of a contradiction. Measured against all 18 catalysts on
# the 2026-11-12 tape, a margin of 2 flags exactly the rows whose published
# cause does not explain the move and nothing else.
SIGN_MARGIN = 2
SIGN_POS = ("beat", "beats", "record", "upgrade", "upgraded", "approval", "approved",
            "surge", "surged", "surging", "soared", "soars", "spiked", "spikes",
            "skyrocketed", "jumped", "jumps", "climbed", "rallied",
            "strong", "stronger", "bullish",
            "rally", "rallying", "higher", "buyback", "repurchase", "awarded",
            "boost", "surpass", "surpassing", "exceed", "exceeding", "tops",
            "outperform", "growth", "positive", "upbeat", "improved",
            "raised guidance", "raises guidance", "raised its", "raises its",
            "record revenue", "record profit")
SIGN_NEG = ("miss", "missed", "misses", "fell short", "short of", "downgrade",
            "downgraded", "weak", "weaker", "weakness", "softer", "lower", "sell-off",
            "selloff", "sold off", "slump", "plunge", "plunged", "warning", "warns",
            "delay", "delayed", "resign", "resignation", "probe", "lawsuit",
            "trading halt", "luld", "loss", "losses", "dilution", "worry", "worried", "concern",
            "concerns", "turmoil", "turbulent", "troubled", "unfavorable", "negative",
            "offering", "at-the-market", "shelf offering", "raise capital",
            "raises capital", "raising capital", "cut guidance", "cuts guidance",
            "lowers guidance", "pullback", "give back", "short interest", "bearish")
# THE HEDGE CLAUSE. A catalyst often states the cause and then reports the DEBATE
# about it - "..., though some question whether backlog can convert into sustained
# profitability and point to continuing operating losses and dilution concerns".
# The negative words there belong to the bears, not to the cause, and counting them
# makes the probe fire on a perfectly good catalyst. So the probe reads only the
# text BEFORE the hedge: the cause is always stated first.
SIGN_HEDGE = re.compile(
    r"\b(?:though|although|however|while others|others (?:worry|focus|caution|argue|note|question)"
    r"|some (?:traders|see|argue|question|count)|while bulls|bulls argued|bears)\b", re.I)

UA = {"User-Agent": "MaxHermes-Cron/1.0"}

# The checkpoint slots cron #17 merges by NAME. A slot is a slot, never a wall clock.
ALLOWED_SLOTS = ("0830", "0920", "0950")
# How late a dispatch may be and still snap down onto the slot it belongs to.
SNAP_MAX_MIN = 90


def resolve_slot(cp):
    """Return (slot, note). A late dispatch snaps DOWN; past the window it refuses.

    A literal `date +%H%M` names an 08:35 execution "0835" -- a slot cron #17 never
    reads, because it merges the checkpoints by slot name. Worse, a phantom slot sorts
    AFTER 0950, so a consumer replaying the checkpoints oldest-first would replay the
    08:30 tape LAST. Measured 2026-11-05: the 08:30 slot's work began at 10:09 ET after
    a platform stall and a wall-clock slot would have named its file 1010.
    """
    if cp in ALLOWED_SLOTS:
        return cp, None
    try:
        mins = int(cp[:2]) * 60 + int(cp[2:])
    except Exception:
        return None, f"unparseable checkpoint slot {cp!r}"
    best = None
    for s in ALLOWED_SLOTS:
        sm = int(s[:2]) * 60 + int(s[2:])
        if sm <= mins and (best is None or sm > best[0]):
            best = (sm, s)
    if best and (mins - best[0]) <= SNAP_MAX_MIN:
        return best[1], (f"slot {cp} snapped DOWN to {best[1]} "
                         f"({mins - best[0]} min late dispatch)")
    return None, (f"checkpoint slot {cp} is more than {SNAP_MAX_MIN} min past its own "
                  f"slot — no filename invented")


def _slot_and_anchor(row_dt, checkpoint=None):
    """Which checkpoint wrote this row, and WHAT PRICE the row's number is anchored to.

    The 08:30 checkpoint runs before the regular session opens, so its price is a
    pre-open print. The 09:50 checkpoint runs AFTER the scanner has rolled `close`
    to the live regular-session price, which FREEZES `premarket_change` and
    `premarket_close` at the 09:30 print. So the 09:50 tape's price and pct are a
    09:30 print, not a 09:50 print - and a reader who does not know that reads a
    stale price as a live one. The row now says which slot wrote it and what the
    price is anchored to (measured 2026-12-02).
    """
    try:
        et = row_dt.astimezone(_et())
    except Exception:
        return "unknown", "unknown anchor"
    stamp = et.strftime("%H:%M")
    slot = (checkpoint or "").strip()
    if not slot:
        slot = "0830" if (et.hour, et.minute) < (9, 30) else "0950"
    if slot == "0830":
        return slot, "pre-open print (%s ET)" % stamp
    return slot, "09:30 print, FROZEN at the open (captured %s ET)" % stamp


def _et():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/New_York")
    except Exception:
        return datetime.timezone(datetime.timedelta(hours=-5))


# WHY THE ANCHOR IS STALE (2026-12-27).
#
# A stale anchor with a frozen roll probe means "no session is moving the scanner's
# figures". That is true on a holiday and on a weekend - and ALSO on a trading day when
# the checkpoint runs after the close. The 09:50 checkpoints of 2026-12-23 and
# 2026-12-24 were stalled by the platform and ran at 21:48 and 20:59 ET; both wrote a
# marker saying "the market is closed" about two TRADING days. A reader of that marker
# concludes the fleet skipped a holiday; the truth is that the slot ran ten hours late.
# The cause decides the remedy, so the marker names it.
EARLY_CLOSES_INLINE = {"2026-11-27": (13, 0), "2026-12-24": (13, 0), "2027-11-26": (13, 0)}


def _calendar_lines(name):
    """The non-comment lines of a _shared calendar file, or None when it is not here.
    Looked up beside this script and in /workspace (where window_check.sh caches it)."""
    for d in (os.path.dirname(os.path.abspath(__file__)), "/workspace"):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                return [ln.split() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    return None


def stale_anchor_cause(session_date, now=None):
    """Why no session is moving the scanner: (cause, phrase).

    cause is 'holiday', 'weekend', 'after_close' or 'unknown'. `session_date` is the
    capture's own date (YYYY-MM-DD); `now` is the read's wall clock (aware, any zone),
    default now. Pure apart from reading the two calendar files.
    """
    et = _et()
    now_et = (now or datetime.datetime.now(et)).astimezone(et)
    try:
        d = datetime.date.fromisoformat(str(session_date))
    except ValueError:
        return "unknown", "the cause is unknown (unreadable session date)"
    if d.weekday() >= 5:
        return "weekend", f"the market is closed ({d.isoformat()} is a weekend)"
    hol = _calendar_lines("nyse-holidays.txt") or []
    if any(row and row[0] == d.isoformat() for row in hol):
        return "holiday", f"the market is closed (US market holiday {d.isoformat()})"
    early = dict(EARLY_CLOSES_INLINE)
    for row in _calendar_lines("nyse-early-closes.txt") or []:
        if len(row) >= 2 and len(row[1]) == 4 and row[1].isdigit():
            early[row[0]] = (int(row[1][:2]), int(row[1][2:]))
    ch, cm = early.get(d.isoformat(), (16, 0))
    close_at = datetime.datetime(d.year, d.month, d.day, ch, cm, tzinfo=et)
    if now_et >= close_at:
        return "after_close", (
            f"the session already closed - this checkpoint ran at "
            f"{now_et.strftime('%Y-%m-%d %H:%M')} ET, after the {d.isoformat()} "
            f"{ch:02d}:{cm:02d} ET close, so there is no pre-market tape left to capture "
            f"(a late fire, not a closed market)")
    return "unknown", ("the cause is unknown - a trading day, before the close, yet no "
                       "session is moving the scanner's figures")


# A CREDIT FAILURE IS NOT A "NO NEWS" ANSWER. The gateway answers an exhausted
# account with "Insufficient credits. This tool costs 200 credits" or "This is a
# paid feature. Today's free allowance is used up" - and a caller that cannot tell
# that from an empty result silently publishes a tape with NO catalysts and reports
# no error at all. Measured 2026-11-13 23:40 ET: every pack answered that way
# after the account's balance ran out mid-run.
CREDIT_MARKERS = ("insufficient credit", "paid feature", "free allowance",
                  "purchase more", "upgrade your plan")


def _is_credit_error(msg):
    m = str(msg or "").lower()
    return any(k in m for k in CREDIT_MARKERS)


# A RATE / QUOTA REFUSAL IS NOT A CREDIT FAILURE AND NOT "NO NEWS" EITHER (2026-11-30).
# The provider says so in words: "5 requests per minute across all callers" for the
# shared free key, and it returns `_meta.rateLimit` = {limit, remaining, resetAt} on
# every answer. Measured 2026-11-30 08:30 ET: the article leg failed on 15 of the 20
# pool names with ONE identical error string - and the capture could not say WHY,
# because it kept only a count. A refusal that names itself is actionable: the capture
# can stop spending, and it can REPORT the refusal instead of publishing a quiet tape.
RATE_MARKERS = ("rate limit", "rate_limit", "ratelimit", "too many requests",
                "requests per minute", "per minute", "quota", "429", "throttle",
                "try again later", "limit reached", "quota exceeded", "plan limit")


def _is_rate_error(msg):
    m = str(msg or "").lower()
    return any(k in m for k in RATE_MARKERS)


# THE PROVIDER'S OWN STATEMENT OF WHAT IT HAS LEFT. `polygon_io_news` returns
# `_meta.rateLimit` = {limit, remaining, resetAt} on every answer, and the capture reads
# it rather than discovering the wall the hard way. Measured 2026-11-30 15:35 UTC:
# {limit: 200, remaining: 43, resetAt: 2026-12-01}. The capture fired up to 60 metered
# requests in a two-second burst (20 names x 3 attempts) against a key whose documented
# shared rate is 5 requests per minute, and 15 of the 20 names came back with the same
# error. The budget is the provider's to state; the capture's job is to spend inside it.
PROVIDER_BUDGET = {"limit": None, "remaining": None, "resetAt": None}

# WHAT THE PIPELINE ACTUALLY DID (2026-11-30). The run's own report carries these, so a
# checkpoint says HOW it spent - not only what it produced.
PIPELINE_STATS = {}


def rpc(pack, tool, args, timeout=120, prefer=None):
    """One JSON-RPC tools/call against a gateway pack.

    The tool's `content` array can carry MORE THAN ONE text block, and each block can be
    a JSON string containing JSON. `ask_pipeworx_grounded` returns two blocks — the
    answer object and the underlying source payload — concatenated in one text run when
    joined. So: parse each block separately, decode up to twice, and pick the first
    document that actually carries what the caller asked for.

    THE SSE FRAME RULE (2026-11-30). A gateway answer is a Server-Sent-Events stream and
    it can carry MORE THAN ONE JSON-RPC frame. The old parse walked the frames in
    REVERSE and took the first one it could decode, so a stream whose LAST frame was not
    the answer was read as a FAILURE — and the call was recorded as `rpc_failed` even
    though the provider HAD answered. The rule here is the one this docstring already
    states for content blocks: take the FIRST frame that actually carries a `result`.
    A stream that carries none IS a real failure — and then its REASON is kept, because
    a failure nobody can explain is a failure nobody can fix.
    """
    url = f"{GATEWAY}/{pack}/mcp"
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": tool, "arguments": args}}
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    key = os.environ.get("PIPEWORX_API_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    try:
        raw = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "ignore")[:300]
        except Exception:
            pass
        return {"error": f"http_{exc.code}", "detail": detail,
                "credit": _is_credit_error(detail), "rate": _is_rate_error(detail)}
    except Exception as exc:
        return {"error": f"transport: {str(exc)[:120]}"}
    # EVERY frame the stream carries, in order.
    frames = []
    try:
        frames.append(json.loads(raw))
    except Exception:
        for line in raw.splitlines():
            if line.startswith("data: "):
                try:
                    frames.append(json.loads(line[6:]))
                except Exception:
                    pass
    data = None
    for f in frames:
        if isinstance(f, dict) and "result" in f:
            data = f
            break
    if data is None:
        # No frame carried a result: a REAL failure. Keep its reason.
        msg = ""
        for f in frames:
            if not isinstance(f, dict):
                continue
            err = f.get("error")
            if isinstance(err, dict):
                msg = str(err.get("message") or err.get("data") or "")
            elif isinstance(err, str):
                msg = err
            if msg:
                break
        if not msg:
            msg = (raw[:200] or "").strip()
        return {"error": (f"rpc_failed: {msg[:140]}" if msg else "rpc_failed"),
                "detail": msg[:300], "raw": raw[:200], "frames": len(frames),
                "credit": _is_credit_error(msg), "rate": _is_rate_error(msg)}
    res = data["result"]
    if res.get("isError"):
        detail = str(res.get("content"))[:300]
        return {"error": "tool_error", "detail": detail,
                "credit": _is_credit_error(detail), "rate": _is_rate_error(detail)}
    # THE PROVIDER'S BUDGET, when it states one. Read it here so the caller can spend
    # inside it rather than discover the wall.
    meta = res.get("_meta")
    if isinstance(meta, dict) and isinstance(meta.get("rateLimit"), dict):
        rl = meta["rateLimit"]
        try:
            PROVIDER_BUDGET["limit"] = rl.get("limit")
            PROVIDER_BUDGET["remaining"] = rl.get("remaining")
            PROVIDER_BUDGET["resetAt"] = rl.get("resetAt")
        except Exception:
            pass

    docs = []
    for c in res.get("content", []) or []:
        if c.get("type") != "text":
            continue
        blob = c.get("text", "")
        for _ in range(3):
            if not isinstance(blob, str):
                break
            try:
                blob = json.loads(blob)
            except Exception:
                break
        if isinstance(blob, dict) and blob:
            docs.append(blob)
    if not docs:
        return {"error": "no_json_content"}
    if prefer:
        for d in docs:
            if any(k in d for k in prefer):
                return d
    return docs[0]


def call_trending():
    """Candidates with a live reason and a timestamp."""
    out = rpc(PACK_STOCKTWITS, "trending_symbols", {}, prefer=["symbols"])
    if "error" in out:
        return {"error": out["error"]}
    rows = []
    for s in out.get("symbols", []) or []:
        tr = s.get("trends") or {}
        rows.append({
            "ticker": (s.get("symbol") or "").upper(),
            "name": s.get("title"),
            "why": (tr.get("summary") or "").strip() or None,
            "ts": tr.get("summary_at"),
            "score": s.get("trending_score"),
            "sector": s.get("sector"),
        })
    return {"rows": [r for r in rows if r["ticker"]]}


def call_scanner_premarket(tickers):
    """The CURRENT session's pre-market print for these tickers.

    The TradingView scanner carries `premarket_change` and `premarket_close`: the move
    and the print of the session that is ABOUT TO OPEN. This is the only source in the
    fleet that answers "what is this name doing right now" before the bell - Yahoo's
    quote fields (and therefore the movers scan) carry the LAST COMPLETED SESSION's
    close and move until the open.

    One POST for the whole candidate set, zipped BY COLUMN NAME so a reordered or
    shortened column list cannot put a price into a percent column. A ticker the
    scanner does not carry is simply ABSENT from the result - the caller must treat
    that as "no pre-market print", never as a zero.
    """
    syms = [t for t in tickers if t]
    if not syms:
        return {"rows": {}, "error": "no tickers"}
    cols = ["name", "description", "premarket_change", "premarket_close",
            "premarket_volume", "exchange", "close"]
    body = {"filter": [{"left": "type", "operation": "equal", "right": "stock"},
                       {"left": "name", "operation": "in_range", "right": syms}],
            "columns": cols, "range": [0, len(syms) + 5]}
    req = urllib.request.Request(
        "https://scanner.tradingview.com/america/scan",
        data=json.dumps(body).encode(),
        headers={**UA, "Content-Type": "application/json"})
    try:
        res = json.loads(urllib.request.urlopen(req, timeout=45).read())
    except Exception as exc:
        return {"rows": {}, "error": f"scanner_failed: {str(exc)[:120]}"}
    out = {}
    for row in res.get("data") or []:
        d = row.get("d") or []
        if len(d) < len(cols):
            continue
        rec = dict(zip(cols, d))
        t = (rec.get("name") or "").upper()
        if not t:
            continue
        try:
            pm_chg = float(rec.get("premarket_change"))
            pm_px = float(rec.get("premarket_close"))
        except (TypeError, ValueError):
            # No pre-market print for this name (it never traded pre-market). That is
            # a fact, and it is published as a NULL number, never as 0.
            continue
        out[t] = {"pct": pm_chg, "price": pm_px,
                   "volume": rec.get("premarket_volume"),
                   "name": rec.get("description"), "exchange": rec.get("exchange"),
                   # THE ANCHOR: the close the pre-market change is measured against.
                   # The scanner publishes it in the SAME response, so the tape can
                   # carry it and the gate can check it - no extra request, no second
                   # source, no calendar.
                   "ref_close": rec.get("close")}
    return {"rows": out, "total": len(out), "requested": len(syms)}


def call_scanner_band(pct=BAND_PCT, limit=1000):
    """The CURRENT session's pre-market BAND: every US stock moving more than +/-pct.

    Two DISJOINT pulls - the gainers (`premarket_change > pct`, sorted descending) and
    the decliners (`premarket_change < -pct`, sorted ascending). A name cannot be in
    both halves, so no record can ever carry two prices, exactly like the movers
    scan's two halves.

    This is the tape's CANDIDATE SOURCE, and it is the reason the tape can serve a
    brief: Yahoo's `top_movers` is a screener over the LAST COMPLETED session, so
    before the open it names YESTERDAY's movers. The band is today's actual pre-market
    tape.

    `range` is a page size, not a filter: each half is checked against `totalCount`
    and a truncated half is REPORTED, never silently published as a whole tape.
    """
    out = {}
    counts = {}
    truncated = []
    for side, op, right, order in (("up", "egreater", pct, "desc"),
                                    ("down", "eless", -pct, "asc")):
        body = {"filter": [{"left": "type", "operation": "equal", "right": "stock"},
                           {"left": "exchange", "operation": "not_in_range",
                            "right": ["OTC"]},
                           {"left": "premarket_change", "operation": op, "right": right}],
                "columns": ["name", "description", "premarket_change", "premarket_close",
                            "premarket_volume", "exchange", "close", "volume",
                            "market_cap_basic"],
                "sort": {"sortBy": "premarket_change", "sortOrder": order},
                "range": [0, limit]}
        req = urllib.request.Request(
            "https://scanner.tradingview.com/america/scan",
            data=json.dumps(body).encode(),
            headers={**UA, "Content-Type": "application/json"})
        try:
            res = json.loads(urllib.request.urlopen(req, timeout=45).read())
        except Exception as exc:
            return {"error": f"band_failed: {str(exc)[:120]}", "rows": {}}
        data = res.get("data") or []
        counts[side] = len(data)
        total = res.get("totalCount")
        if isinstance(total, int) and total > len(data):
            truncated.append(f"{side}: {len(data)} of {total}")
        for row in data:
            d = row.get("d") or []
            if len(d) < 7:
                continue
            rec = dict(zip(["name", "description", "premarket_change", "premarket_close",
                            "premarket_volume", "exchange", "close", "volume",
                            "market_cap_basic"], d))
            t = (rec.get("name") or "").upper()
            if not t:
                continue
            try:
                pm_chg = float(rec.get("premarket_change"))
                pm_px = float(rec.get("premarket_close"))
            except (TypeError, ValueError):
                continue
            out[t] = {"pct": pm_chg, "price": pm_px,
                      "volume": rec.get("premarket_volume"),
                      "name": rec.get("description"), "exchange": rec.get("exchange"),
                      # THE ANCHOR, from the SAME response - see anchor_health().
                      "ref_close": rec.get("close"),
                      # THE SEGMENT SIGNAL, from the SAME response (2026-11-30). The
                      # catalyst pipeline routes the small-cap segment to SEC EDGAR
                      # first, and this column is what tells it which segment a name is
                      # in - at ZERO extra requests, because it rides the band pull.
                      "market_cap": rec.get("market_cap_basic"),
                      # The REGULAR session's volume, from the same response. It is NOT
                      # the tape's `volume` (that is the pre-market print's size); it is
                      # here for the ROLL PROBE, which watches it accumulate.
                      "reg_volume": rec.get("volume")}
    return {"rows": out, "up": counts.get("up", 0), "down": counts.get("down", 0),
            "total": len(out), "truncated": truncated}


def anchor_health(pm_rows):
    """Is the scanner's PRE-MARKET SESSION live, or is its anchor stale?

    TradingView measures `premarket_change` against the previous close, and the
    scanner publishes that same previous close in its `close` column. So on a live
    pre-market session the tape's own numbers must satisfy

        premarket_close / (1 + premarket_change/100)  ==  close

    and the check needs no calendar, no second source and no extra request.

    When the market is SHUT the scanner does not roll the pre-market session forward:
    it keeps serving the PREVIOUS session's anchor, so the implied reference stays one
    session behind the `close` column published beside it. Measured 2026-11-26
    (Thanksgiving): 242 of 242 tickers shared the previous tape's implied reference,
    and 56 of the 365 priced rows came out with a FLIPPED SIGN.

    The verdict is deliberately three-valued. `stale` means the anchor is provably
    wrong, so the capture must not publish. `unknown` means the sample cannot decide
    (a thin band, or a scanner that stopped publishing `close`), and the capture
    proceeds - a quiet pre-market must never be read as a closed market.
    """
    checked = 0
    matched = 0
    offenders = []
    for tk, r in (pm_rows or {}).items():
        pct = r.get("pct")
        price = r.get("price")
        ref = r.get("ref_close")
        if pct is None or price is None or ref in (None, ""):
            continue
        try:
            pct = float(pct)
            price = float(price)
            ref = float(ref)
        except (TypeError, ValueError):
            continue
        if ref <= 0 or pct <= -100:
            continue
        implied = price / (1.0 + pct / 100.0)
        checked += 1
        if abs(implied - ref) / ref <= ANCHOR_TOLERANCE:
            matched += 1
        elif len(offenders) < 5:
            offenders.append(f"{tk}: implied {implied:.4f} vs close {ref:.4f}")
    ratio = (matched / checked) if checked else None
    stale = bool(checked >= ANCHOR_MIN_SAMPLE and ratio < ANCHOR_MATCH_FLOOR)
    return {"checked": checked, "matched": matched, "ratio": ratio, "stale": stale,
            "unknown": bool(checked < ANCHOR_MIN_SAMPLE),
            "tolerance": ANCHOR_TOLERANCE, "floor": ANCHOR_MATCH_FLOOR,
            "offenders": offenders}


def _same_number(a, b, rel=1e-9):
    """Are these two numbers the same figure? A live price and a settled close are
    never the same; a float's own noise never is either."""
    try:
        a = float(a)
        b = float(b)
    except (TypeError, ValueError):
        return a == b
    if a == b:
        return True
    scale = max(abs(a), abs(b), 1e-12)
    return abs(a - b) / scale <= rel


def call_scanner_closes(tickers):
    """The scanner's `close` and `volume` for these tickers, in ONE post.

    The roll probe needs a SECOND sample of the same two columns, and it needs
    them for the SAME names it sampled the first time - so they can be compared
    name by name.
    """
    syms = [t for t in tickers if t]
    if not syms:
        return {"rows": {}, "error": "no tickers"}
    cols = ["name", "description", "close", "volume"]
    body = {"filter": [{"left": "type", "operation": "equal", "right": "stock"},
                       {"left": "name", "operation": "in_range", "right": syms}],
            "columns": cols, "range": [0, len(syms) + 5]}
    req = urllib.request.Request(
        "https://scanner.tradingview.com/america/scan",
        data=json.dumps(body).encode(),
        headers={**UA, "Content-Type": "application/json"})
    try:
        res = json.loads(urllib.request.urlopen(req, timeout=45).read())
    except Exception as exc:
        return {"rows": {}, "error": f"scanner_failed: {str(exc)[:120]}"}
    out = {}
    for row in res.get("data") or []:
        d = row.get("d") or []
        if len(d) < len(cols):
            continue
        rec = dict(zip(cols, d))
        t = (rec.get("name") or "").upper()
        if not t:
            continue
        out[t] = {"close": rec.get("close"), "volume": rec.get("volume")}
    return {"rows": out, "total": len(out)}


def probe_session_roll(band_rows, delay_s=ROLL_PROBE_DELAY_S):
    """Has the scanner's `close` column ROLLED from a settled close to a LIVE price?

    The anchor invariant is instant-bound (see the ROLL PROBE constants), so when the
    anchor disagrees the capture has to tell two states apart:

      * the market is SHUT - the scanner is serving a pre-market session it never
        rolled forward, and every move on the tape is measured from the wrong base.
        The tape must NOT be written. (Thanksgiving, 2026-11-26.)
      * the market is OPEN and the regular session has started - the scanner rolled
        its `close` column to the LIVE price while the pre-market columns froze at
        their last values. The tape's moves are measured against the TRUE previous
        close and the tape SHOULD be written. (2026-11-27 09:50 ET, twenty minutes
        after the open.)

    The discriminator is physical and needs no calendar and no second source: a
    SETTLED close does not move and a LIVE price does. So the probe takes its own
    second sample of the same names and asks whether the scanner's figures moved.

    A SHUT market is still refused: the probe only decides WHICH of the two
    wrong-looking states the capture is standing in.
    """
    sample = []
    for tk, r in sorted((band_rows or {}).items(),
                         key=lambda kv: -abs(kv[1].get("pct") or 0)):
        if len(sample) >= ROLL_PROBE_SAMPLE:
            break
        c = r.get("ref_close")
        if c in (None, ""):
            continue
        try:
            float(c)
        except (TypeError, ValueError):
            continue
        sample.append(tk)
    if len(sample) < 5:
        return {"sampled": len(sample), "checked": 0, "live": 0, "ratio": None,
                "live_session": False, "need": 0, "window_s": 0,
                "error": "no_sample", "examples": []}
    try:
        time.sleep(delay_s)
    except Exception:
        pass
    second = call_scanner_closes(sample)
    rows = second.get("rows") or {}
    checked = 0
    live = 0
    examples = []
    for tk in sample:
        r1 = (band_rows or {}).get(tk) or {}
        r2 = rows.get(tk)
        if not r2:
            continue
        c1 = r1.get("ref_close")
        c2 = r2.get("close")
        if c1 in (None, "") or c2 in (None, ""):
            continue
        checked += 1
        v1 = r1.get("reg_volume")
        v2 = r2.get("volume")
        # The regular session's VOLUME accumulates every second while it runs, and a
        # settled figure never moves - so it is the artifact-proof signal. A `close`
        # that moved is corroboration, but it has to be a real move, not a rounding
        # wobble.
        vol_moved = (v1 is not None and v2 is not None and not _same_number(v1, v2))
        close_moved = not _same_number(c1, c2)
        if vol_moved or close_moved:
            live += 1
            if len(examples) < 5:
                examples.append(f"{tk}: close {c1} -> {c2}, volume {v1} -> {v2}")
    need = max(ROLL_PROBE_MIN_LIVE, int(ROLL_PROBE_MIN_RATIO * checked))
    live_session = bool(checked and live >= need)
    return {"sampled": len(sample), "checked": checked, "live": live,
            "ratio": (live / checked) if checked else None,
            "live_session": live_session, "need": need, "window_s": delay_s,
            "error": second.get("error"), "examples": examples}


def call_top_movers(category="gainers", limit=40):
    """Ground-truth prices for the movers."""
    out = rpc(PACK_MARKET, "top_movers", {"category": category, "limit": limit}, prefer=["movers"])
    if "error" in out:
        return {"error": out["error"]}
    movers = {}
    for m in out.get("movers", []) or []:
        movers[(m.get("symbol") or "").upper()] = {
            "price": m.get("price"), "change_pct": m.get("change_pct"),
            "volume": m.get("volume"), "name": m.get("name"),
            "exchange": m.get("exchange")}
    return {"movers": movers, "as_of": out.get("as_of"), "total": out.get("total")}


def call_grounded(ticker, name=None, attempts=ROUTER_ATTEMPTS):
    """A per-name catalyst with evidence, URL and confidence.

    RETRIED, because the router's failure is intermittent and the call is cheap.
    Measured 2026-11-17: the SAME question for the SAME ticker answered on call 1
    (confidence 0.95) and refused on call 2 - the capability is there, the timing
    is not. One attempt turned a 60-80% per-call success into a 60-80% per-name
    success, which is what left 13 of the 15 movers on the 2026-11-16 08:30 board
    unexplained (2/15 = 13%, below the 30% floor) at 08:30 AND again at 09:50.

    WHAT IS RETRIED: a call that produced no usable answer - a transport error, a
    `tool_error`, a refusal, or an empty answer. Those are the intermittent class.
    WHAT IS NOT: a call that DID answer. Our own filters (a restated price move, a
    filing-index entry, confidence < 0.6) blank the answer afterwards, and asking
    again until one passes would be fishing for a better answer rather than a
    different one.
    """
    who = f"{name} ({ticker})" if name else ticker
    # Ask for NEWS routing explicitly. The router will otherwise reach for SEC filings
    # first and come back empty ("not_in_source") on a name that moved on a press release.
    q = (f"What specific news, press release, analyst action or corporate event moved "
         f"{who} stock sharply right now? Prefer company news, press releases and news wires "
         "over SEC filing index entries. Give the one-clause reason and the source URL.")
    last = None
    for attempt in range(1, max(1, int(attempts)) + 1):
        out = rpc(PACK_MARKET, "ask_pipeworx_grounded", {"question": q},
                  prefer=["ask_pipeworx_grounded"])
        if "error" in out:
            # A TRANSPORT/TOOL failure: the intermittent class. Remember it and ask
            # again - it is the class that measured 60-80% recoverable.
            last = {"error": out["error"]}
            if attempt < attempts:
                time.sleep(0.6 * attempt)
            continue
        r = out.get("ask_pipeworx_grounded") or {}
        ans = (r.get("answer") or "").strip()
        if not ans:
            # The router REFUSED or answered nothing - also intermittent: measured
            # `not_in_source` and `tool_error` on consecutive calls for one ticker.
            last = {"error": "router_refused",
                    "refusal": r.get("refusal_reason"), "tool_used": r.get("tool_used")}
            if attempt < attempts:
                time.sleep(0.6 * attempt)
            continue
        # It ANSWERED. The filters below decide whether the answer is publishable;
        # a filtered answer is not a reason to ask again.
        # The router sometimes restates the PRICE MOVE instead of naming a catalyst, and
        # sometimes reaches for the wrong source. Both are caught here, not downstream.
        if re.search(r"(moved|rose|fell|up |down )\s*\$?\d|\d+(\.\d+)?%\s*(increase|decrease|move)", ans, re.I):
            ans = ""
        newsish = ("news", "press", "wire", "article", "headline", "8k", "sec_events")
        tool = (r.get("tool_used") or "")
        if ans and not any(t in tool.lower() for t in newsish):
            ans = ""                      # a filing index entry is not a catalyst
        conf = r.get("confidence") or 0
        if ans and conf < 0.6:
            ans = ""
        return {"answer": ans or None, "evidence": r.get("evidence"),
                "confidence": conf, "refusal": r.get("refusal_reason"),
                "tool_used": r.get("tool_used"), "second_source": r.get("second_source")}
    # EVERY ATTEMPT FAILED. The name keeps its price and NO cause - and the failure
    # is REPORTED (see `router_error` in resolve_catalysts), because a name that lost
    # its explanation to a provider hiccup must not be published as a name that has
    # no news.
    return last or {"error": "router_failed"}


def fetch_articles(ticker, limit=8, attempts=3):
    """The provider's articles for one ticker, with the FAILURE kept separate.

    Returns (articles, error).

    IT RETRIES, because the pack FAILS INTERMITTENTLY: measured 2026-11-13
    23:50-00:20 ET, the same ticker returned `tool_error` for 8 calls in one batch
    and answered the next 18. And the failure is kept SEPARATE from the empty
    result on purpose: "the provider errored" and "the provider holds nothing" are
    different facts, and the second one silently costs a name its dated catalyst -
    the pipeline would send it to the expensive router and publish a price with no
    cause, which is exactly what the article-first design is here to prevent.

    IT ALSO STOPS EARLY ON A REPEATED ERROR (2026-11-17). An article call is 200
    CREDITS, so three attempts on a ticker whose index does not exist cost 600
    credits and return the same nothing. Measured 2026-11-17 06:4x ET: DVLT's
    article feed answered `tool_error` on 4 of 4 calls and a bare empty result on
    a fifth - the index is not coming back. Two consecutive IDENTICAL failures are
    a dead index, not a blip, so the third attempt is spent only when the error
    CHANGED (a transient failure that is recovering). A transient sequence
    (error A, error B, success) still gets its third chance; a persistent one
    (error A, error A) stops at two.
    """
    err = None
    detail = None
    last_err = None
    for i in range(attempts):
        out = rpc(PACK_POLYGON, "polygon_io_news", {"ticker": ticker, "limit": limit},
                  prefer=["results"])
        if "error" not in out:
            res = out.get("results")
            return (res if isinstance(res, list) else []), None
        err = out.get("error")
        detail = out.get("detail")
        if out.get("credit") or out.get("rate"):
            # The account is exhausted, or the SHARED key is throttling us. Retrying
            # cannot help and would only spend the run's budget - and, on a shared
            # key, it would spend the OTHER callers' budget too. Fail fast and let
            # the run REPORT it (2026-11-30).
            return [], f"{err}: {detail}" if detail else err
        if err == last_err and i + 1 < attempts:
            # THE SAME ERROR TWICE = A DEAD INDEX, NOT A BLIP. Stop here and save the
            # third metered call; the router covers this name instead, and the
            # router's failure is now REPORTED rather than silently blanking it.
            break
        last_err = err
        time.sleep(0.4 * (i + 1))
    return [], (f"{err}: {detail}" if detail else err)


def call_polygon_news(ticker, limit=8):
    """The provider's articles for one ticker, each with its own publication stamp.

    WHY THIS IS NOT THE ROUTER
    --------------------------
    `ask_pipeworx_grounded` answers "what happened" and returns a SUMMARY of an
    article. It does not return the article's date, and it does not return the URL
    even when the question demands it (measured 2026-11-09: the question said "Give
    the one-clause reason and the source URL" and the payload carried no URL and no
    date). A summary with no date cannot be age-checked, and an un-age-checkable
    summary is exactly how a ten-month-old press release becomes this morning's
    headline at `conf: high`.

    The provider is reachable through the same gateway under its own pack, and every
    article carries `published_utc`, `article_url`, `title` and `description`. That is
    the field the staleness gate needs.
    """
    arts, _err = fetch_articles(ticker, limit=limit)
    return arts


def _parse_iso(s):
    """An ISO-8601 stamp as an aware datetime, or None."""
    try:
        raw = str(s).strip().replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(raw)
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def _iso_z(dt):
    return dt.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


# Words that carry no signal when matching an article to a catalyst sentence.
_STOP = {"the", "and", "for", "with", "its", "was", "were", "has", "have", "had",
         "that", "this", "from", "after", "into", "over", "than", "then", "they",
         "stock", "shares", "company", "announced", "reported", "said"}


def _tokens(text):
    if not text:
        return set()
    return {t for t in re.findall(r"[a-z0-9]{3,}", str(text).lower()) if t not in _STOP}


def resolve_news_date(ticker, answer, cutoff, articles=None):
    """Date a grounded catalyst, and expose how fresh that company's news actually is.

    Returns (news_date_iso, news_url, freshest_iso):
      * news_date_iso - the publication stamp of the article the catalyst came from:
                        the best textual match to the grounded answer, or the
                        freshest article for the name when nothing matches. None if
                        no date could be resolved.
      * news_url      - that article's URL, so the claim can be checked. None if
                        there is no article.
      * freshest_iso  - the publication stamp of the NEWEST dated article the
                        provider holds for this company, or None.

    The gate reads `freshest_iso`, not `news_date_iso`, and that is deliberate. The
    router reads the SAME provider, so if the provider's newest article for a name
    is old, the router cannot have found anything newer - and its answer is not
    about today's move no matter how confident it sounds. Gating on the match alone
    would let a good-text match to a January article through.

    `cutoff` is the capture instant: an article published after the snapshot cannot
    be the cause of a move the snapshot recorded.

    `articles` is the ALREADY-FETCHED article list, when the caller has one. The
    article-first pipeline fetches every name's articles ONCE and reuses the list
    here, so a dated catalyst costs one provider call instead of two.
    """
    if articles is None:
        articles = call_polygon_news(ticker)
    dated = []
    for a in articles:
        # The caller may hand over the RAW articles or the ALREADY-PARSED (dt, a)
        # pairs the pipeline built. Both are accepted, so one fetch serves both.
        if isinstance(a, tuple):
            dt, art = a
        else:
            dt = _parse_iso(a.get("published_utc"))
            art = a
        if dt is None:
            continue
        if cutoff is not None and dt > cutoff:
            continue
        dated.append((dt, art))
    if not dated:
        return None, None, None
    dated.sort(key=lambda p: p[0], reverse=True)
    freshest_dt, freshest = dated[0]

    chosen_dt, chosen = freshest_dt, freshest
    if answer:
        aw = _tokens(answer)
        if aw:
            scored = []
            for dt, a in dated:
                at = _tokens((a.get("title") or "") + " " + (a.get("description") or ""))
                scored.append((len(aw & at), dt, a))
            scored.sort(key=lambda s: (-s[0], -s[1].timestamp()))
            if scored and scored[0][0] > 0:
                chosen_dt, chosen = scored[0][1], scored[0][2]
    return _iso_z(chosen_dt), chosen.get("article_url"), _iso_z(freshest_dt)


# ---------------------------------------------------------------------------
# THE SOURCE OF RECORD: SEC EDGAR (2026-11-17)
# ---------------------------------------------------------------------------
# WHY THIS EXISTS. The news vendor's TICKER INDEX is the capture's only news path,
# and for a nano-cap it is a hole. Measured 2026-11-17 on the thirteen movers the
# 2026-11-16 08:30 board could not explain: EIGHT of them have ZERO articles in the
# vendor's index, and the other five hold articles from 2024-2026-07 - ZERO of the
# thirteen had an in-window article. The provider cannot cover this population, so
# the coverage floor could not be cleared no matter how the budget was spent.
#
# EDGAR IS THE SOURCE OF RECORD FOR A US LISTED ISSUER, and it is FREE:
#   * `company_tickers.json` maps a ticker to its CIK (one fetch, cached per run);
#   * the full-text search endpoint, queried BY CIK and by date, returns the
#     company's own filings with their filing date, form type and - for an 8-K -
#     the ITEM NUMBERS, which are a catalyst classification in themselves:
#     1.01 material definitive agreement, 2.02 results of operations,
#     3.01 failure to satisfy a continued listing rule, 3.02 unregistered sale of
#     equity, 4.02 non-reliance on previously issued financial statements,
#     7.01 Regulation FD (usually a press release), 8.01 other events;
#   * the filing's EX-99.1 exhibit is the PRESS RELEASE, and its first line is the
#     catalyst headline.
#
# MEASURED YIELD on the same thirteen: EIGHT of them have a catalyst-bearing filing
# inside the window, and the items are the causes - DVLT 8-K item 3.01 (a continued
# listing failure) on 2026-11-13, CGON 8-K item 7.01 (a press release: "PIVOT-006
# Phase 3 Registrational Trial Demonstrates Unprecedented Improvement in
# Recurrence-Free Survival") on 2026-11-16, LXEO 8-K item 2.02 (results of
# operations) on 2026-11-16, SHFS 8-K items 1.01 + 3.02 (a definitive agreement and
# an unregistered equity sale) on 2026-11-12.
#
# WHAT IT DOES NOT COVER: a press release that was never FILED. GMM's Nov-16
# Anthropic announcement was a GlobeNewswire release with no filing, and the
# vendor's index does not hold it either - so GMM stays unexplained, and that is
# the honest result. EDGAR covers FILINGS; the vendor covers what it covers; a
# press release that reaches neither is a name with no findable cause.
#
# It is therefore PHASE B: after the provider's article feed (whose per-ticker
# sentiment is the EXACT direction) and BEFORE the grounded router (which costs
# $0.02 a call and usually returns an UNDATED summary). A dated filing beats an
# undated summary, and it is free.
EDGAR_UA = "MavisFleet/1.0 (mavis-agent@example.com)"
EDGAR_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
EDGAR_SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
EDGAR_ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accn}/{name}"
# The forms that can plausibly BE the cause of a move on a pre-open tape. 13F/13D/
# SC 13G are HOLDINGS reports - a fund's position is not a cause of a move - and
# they are excluded, or every mid-cap would "have a filing" every fortnight.
EDGAR_CATALYST_FORMS = {
    "8-K", "8-K/A", "6-K", "6-K/A", "20-F", "20-F/A", "10-Q", "10-Q/A", "10-K",
    "10-K/A", "424B5", "424B3", "424B4", "S-1", "S-1/A", "F-1", "F-1/A", "40-F",
}
# THE 8-K ITEM NUMBERS, as a catalyst CLASS. An item number is a filing's own
# statement of what happened, and it is dated and checkable.
EDGAR_ITEMS = {
    "1.01": ("Entry into a Material Definitive Agreement", "acquisition"),
    "1.02": ("Termination of a Material Definitive Agreement", "acquisition"),
    "1.03": ("Bankruptcy or Insolvency", "other"),
    "2.01": ("Completion of Acquisition or Disposition of Assets", "acquisition"),
    "2.02": ("Results of Operations and Financial Condition", "earnings"),
    "3.01": ("Failure to Satisfy a Continued Listing Rule", "listing"),
    "3.02": ("Unregistered Sale of Equity Securities", "offering"),
    "3.03": ("Material Modification to Rights of Security Holders", "other"),
    "4.01": ("Change in Certifying Accountant", "other"),
    "4.02": ("Non-Reliance on Previously Issued Financial Statements", "other"),
    "5.02": ("Departure or Election of Directors or Officers", "other"),
    "5.07": ("Submission of Matters to a Vote of Security Holders", "other"),
    "7.01": ("Regulation FD Disclosure", "other"),
    "8.01": ("Other Events", "other"),
    "9.01": ("Financial Statements and Exhibits", "other"),
}
EDGAR_WORKERS = 4


# ---- THE GUIDANCE DELTA (2026-12-02) ----------------------------------------
# Measured 2026-12-02: GTLB was the 09:50 board's headline mover at +26.9% on a
# Q3 FY27 beat-and-raise, and gave back 87% of the gap within the hour. The
# board could see the move and the catalyst, but not that the move was 11.7x the
# size of the guidance change that caused it (+26.93% gap against a +2.30% FY27
# revenue raise). A gap that large relative to the news is a RE-RATING, and
# re-ratings are what fade.
#
# The delta is read from the researched catalyst TEXT, but ONLY when the text
# names an explicit prior AND a new guided figure. A RANGE - "$1,156-1,158M" - is
# NOT a prior and a new: its width is ~0.2%, not a 2.3% raise, so reading it as
# one would publish a WRONG ratio. A range therefore yields None and the cell
# reads n/a.
#
# This is deliberately CONSERVATIVE: a wrong ratio is worse than no ratio, and the
# cell is a DESCRIPTOR - no row is dropped, de-ranked or excluded for it.
_GUIDE_VERB_RE = re.compile(
    r"\b(raised?|lifted?|boosted?|hiked?|trimmed?|cut|lowered?|reduced?)\b",
    re.IGNORECASE)

# "X from Y" - the NEW figure first, the prior second.
_GUIDE_PAIR_RE = re.compile(
    r"\$?([0-9][0-9,.]*[bm]?)\s+from\s+\$?([0-9][0-9,.]*[bm]?)",
    re.IGNORECASE)

# "to Y from Z" - the new figure, then the prior.
# A PRICE TARGET is an analyst action on a share price, not a change in what
# the company guides. It must never become a gap-vs-guidance-change ratio.
_GUIDE_NOT_RE = re.compile(
    r"\b(price\s+target|target\s+price|analyst|rating|upgrade|downgrade)\b",
    re.IGNORECASE)

# A figure that is itself a RANGE is not a single number, and reducing it to
# one endpoint would publish a number the headline never stated.
_RANGE_IN_PAIR_RE = re.compile(
    r"\$?[0-9][0-9,.]*[bm]?[-–—]\$?[0-9]",
    re.IGNORECASE)

# A range BESIDE the matched number is the same defect: the figure the
# headline states is a range, not a point.
_RANGE_BESIDE_RE = re.compile(
    r"\$?[0-9][0-9,.]*[bm]?[-–—]\$?[0-9][0-9,.]*[bm]?",
    re.IGNORECASE)

# "from X to Y" - the prior figure, then the new one.
_GUIDE_FROM_TO_RE = re.compile(
    r"\s+from\s+\$?([0-9][0-9,.]*[bm]?)\s+to\s+\$?([0-9][0-9,.]*[bm]?)",
    re.IGNORECASE)

# "to Y from Z" - the new figure, then the prior.
_GUIDE_PAIR_REV_RE = re.compile(
    r"\$?([0-9][0-9,.]*[bm]?)\s+to\s+\$?([0-9][0-9,.]*[bm]?)"
    r"\s+from\s+\$?([0-9][0-9,.]*[bm]?)",
    re.IGNORECASE)


def _scale(v, suffix):
    """A $m / $b figure scaled to absolute units."""
    if not suffix:
        return v
    s = suffix.lower()
    if s == "b":
        return v * 1000.0
    return v


def _suffix_of(raw):
    """The $m/$b suffix of a matched figure, from the raw match text."""
    tail = str(raw)[-1:].lower()
    return tail if tail in ("b", "m") else None


def _split_figure(raw):
    """A matched figure as (value, suffix) - the number and its $m/$b suffix.

    The suffix is GLUED to the number in the pattern (so the engine can never
    backtrack it away), which means it has to be split off again here.
    """
    s = str(raw)
    suffix = _suffix_of(s)
    if suffix:
        s = s[:-1]
    try:
        return float(s.replace(",", "")), suffix
    except (TypeError, ValueError):
        return None, None


def _pair_numbers(m, gi, gj, span=None):
    """The two numbers of a matched pair, or (None, None).

    A matched figure may itself be a RANGE, and a range is NOT a single
    number. A range is rejected here rather than reduced to its first endpoint,
    because reducing it would publish a ratio computed from a number the
    headline never stated.

    The range test looks at the SURROUNDING text, not just the matched span:
    the form 'to $1,156-1,158M from $1,129-1,133M' puts the range BESIDE the
    matched number, so the matched span alone never sees it.
    """
    a, a_sfx = _split_figure(m.group(gi))
    b, b_sfx = _split_figure(m.group(gj))
    if a is None or b is None:
        return None, None
    window = span if span is not None else m.group(0)
    if _RANGE_IN_PAIR_RE.search(window) or _RANGE_BESIDE_RE.search(window):
        return None, None
    return (_scale(a, a_sfx), _scale(b, b_sfx))


def guidance_delta_pct(text):
    """The % change in a guided metric named by a catalyst headline, or None.

    None is the common answer and it is the HONEST one: it means the text did
    not name an explicit prior and a new guided figure. Only a pair of figures
    yields a delta, and the pair must be GUIDANCE - a price target is not a
    guidance change, and neither is a beat.
    """
    if not text:
        return None
    t = str(text)
    # A guidance VERB must be present - otherwise a random pair of numbers in a
    # headline (a beat, a price target) is not a guidance change.
    if not _GUIDE_VERB_RE.search(t):
        return None
    # ... and it must be the GUIDANCE sense of that verb.
    if _GUIDE_NOT_RE.search(t):
        return None
    # "to Y from Z" - the new figure first.
    m = _GUIDE_PAIR_REV_RE.search(t)
    if m:
        new, old = _pair_numbers(m, 1, 2, span=t[max(0, m.start() - 40):m.end() + 40])
        if new is None:
            return None
        return (new - old) / abs(old) * 100.0
    # "X from Y" - the prior figure first.
    m = _GUIDE_PAIR_RE.search(t)
    if m:
        new, old = _pair_numbers(m, 1, 2, span=t[max(0, m.start() - 40):m.end() + 40])
        if new is None:
            return None
        return (new - old) / abs(old) * 100.0
    # "from X to Y" - the prior figure first and the new one after it.
    m = _GUIDE_FROM_TO_RE.search(t)
    if m:
        old, new = _pair_numbers(m, 1, 2, span=t[max(0, m.start() - 40):m.end() + 40])
        if new is None:
            return None
        return (new - old) / abs(old) * 100.0
    return None

def infer_cat(text):
    if not text:
        return "other"
    t = text.lower()
    for cat, pat in CAT_PATTERNS:
        if re.search(pat, t):
            return cat
    return "other"


def _http_get(url, headers=None, timeout=30):
    """One GET. Returns the body as text, or None."""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
    except Exception:
        return None


def edgar_ticker_ciks():
    """ticker -> CIK, from the SEC's own mapping file. Fetched once per run.

    10,404 entries, ~800 KB, ~1.2 s. Cached for the process: the capture asks
    about at most a couple of dozen names and this file answers all of them.
    """
    cached = getattr(edgar_ticker_ciks, "_map", None)
    if cached is not None:
        return cached
    out = {}
    body = _http_get(EDGAR_TICKERS_URL, headers={"User-Agent": EDGAR_UA}, timeout=60)
    if body:
        try:
            for v in json.loads(body).values():
                t = str(v.get("ticker") or "").upper()
                if t:
                    out[t] = str(v.get("cik_str")).zfill(10)
        except Exception:
            out = {}
    edgar_ticker_ciks._map = out
    return out


def _strip_html(html):
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", html or "")
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = html_mod.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def _edgar_headline(text):
    """The catalyst line out of a filing document or its press-release exhibit.

    A press-release exhibit begins with its headline in a heading tag, and the
    stripped text starts with the EDGAR plumbing ("EX-99.1 2 <file> EX-99.1
    Exhibit 99.1"), so the boilerplate is cut before the headline is taken. A
    filing's COVER PAGE ("(Exact name of registrant as specified in its
    charter) Delaware 001-41925...") is not a catalyst, so it is refused and the
    caller falls back to the filing's item numbers.
    """
    t = _strip_html(text)
    if not t:
        return None
    # THE EDGAR PLUMBING. An exhibit's stripped text opens with a run of tokens
    # that are not part of the document: "EX-99.1 2 <file>.htm EX-99.1 EX-99.1
    # Exhibit 99.1 <HEADLINE>". They are peeled off one at a time until the text
    # stops looking like plumbing.
    for _ in range(8):
        before = t
        t = re.sub(r"^(?:EX-?99\.\d+|EXHIBIT\s+99\.\d+|Exhibit\s+99\.\d+|\d+)\s+", "",
                   t, flags=re.I)
        t = re.sub(r"^[\w\-\.]+\.(?:htm|html|txt)\s+", "", t, flags=re.I)
        t = t.strip()
        if t == before:
            break
    for marker in ("UNITED STATES SECURITIES AND EXCHANGE COMMISSION",
                   "CURRENT REPORT", "FORWARD-LOOKING STATEMENTS"):
        i = t.find(marker)
        if i >= 0:
            t = t[i + len(marker):].strip()
    t = re.sub(r"^(?:Pursuant to [^.]*\.\s*)+", "", t, flags=re.I).strip()
    # THE COVER PAGE IS NOT A CATALYST. These are the openings of an SEC form's
    # own boilerplate; a headline never starts like one.
    if re.match(r"(?i)^\s*(?:\(?\s*Exact name of (?:the )?registrant|WASHINGTON,?\s*D\.?C\.?|"
                r"FORM\s+(?:8-K|6-K|10-Q|10-K|20-F|S-1)|Report of Foreign Private Issuer|"
                r"Annual Report|PROSPECTUS|This report on Form|"
                r"(?:This|the) (?:report|document) contains forward-looking)", t):
        return None
    m = re.match(r"(.{20,220}?\.)(?:\s|$)", t)
    cand = m.group(1) if m else t[:220]
    cand = re.sub(r"\s+", " ", cand).strip()
    if len(cand) < 25:
        return None
    return cand or None


def _edgar_exhibit(cik, accn):
    """The press-release exhibit of a filing, if it has one.

    A filing's index lists its documents, and the EX-99.x exhibit is the PRESS
    RELEASE - which is where the catalyst headline lives. The primary document of
    an 8-K is the cover page, which says nothing about what happened.
    """
    accn = (accn or "").replace("-", "")
    if not accn:
        return None
    body = _http_get(EDGAR_ARCHIVE_URL.format(cik=cik, accn=accn, name="index.json"),
                     headers={"User-Agent": EDGAR_UA}, timeout=30)
    if not body:
        return None
    try:
        items = (json.loads(body).get("directory") or {}).get("item") or []
    except Exception:
        return None
    names = [it.get("name") for it in items
             if str(it.get("name") or "").lower().endswith((".htm", ".html"))
             and re.search(r"ex.?99", str(it.get("name") or ""), re.I)]
    if not names:
        return None
    names.sort(key=lambda n: (0 if re.search(r"ex.?99\.?1\b", n, re.I) else 1, n))
    doc = _http_get(EDGAR_ARCHIVE_URL.format(cik=cik, accn=accn, name=names[0]),
                    headers={"User-Agent": EDGAR_UA}, timeout=30)
    return doc or None


def edgar_filings(ticker, cutoff, ciks=None):
    """This issuer's catalyst-bearing filings inside the window.

    The window is CATALYST_MAX_AGE_DAYS back from the capture date and ENDS on
    the capture date: a filing after the snapshot cannot have caused the move the
    snapshot recorded.
    """
    ciks = ciks if ciks is not None else edgar_ticker_ciks()
    cik = (ciks or {}).get((ticker or "").upper())
    if not cik:
        return []
    end = cutoff.date() if cutoff is not None else datetime.date.today()
    start = end - datetime.timedelta(days=CATALYST_MAX_AGE_DAYS)
    url = (f"{EDGAR_SEARCH_URL}?ciks={cik}&dateRange=custom"
           f"&startdt={start.isoformat()}&enddt={end.isoformat()}")
    body = _http_get(url, headers={"User-Agent": EDGAR_UA}, timeout=30)
    if not body:
        return []
    try:
        hits = (json.loads(body).get("hits") or {}).get("hits") or []
    except Exception:
        return []
    out = []
    for h in hits:
        s = h.get("_source") or {}
        forms = [f for f in (s.get("root_forms") or []) if f in EDGAR_CATALYST_FORMS]
        if not forms:
            continue
        fd = s.get("file_date")
        if not fd:
            continue
        try:
            if datetime.date.fromisoformat(fd) > end:
                continue
        except Exception:
            continue
        items = [i for i in (s.get("items") or []) if i]
        out.append({
            "date": fd,
            "form": forms[0],
            "items": items,
            "accn": s.get("adsh") or "",
            "cik": cik,
            "doc": (h.get("_id") or "").split(":")[-1],
            "index_url": EDGAR_ARCHIVE_URL.format(
                cik=cik, accn=(s.get("adsh") or "").replace("-", ""),
                name=f"{(s.get('adsh') or '').replace('-', '')}-index.htm"),
        })
    out.sort(key=lambda f: (f["date"], f["form"]), reverse=True)
    return out


def edgar_catalyst(ticker, cutoff, ciks=None):
    """A DATED, CHECKABLE catalyst from SEC EDGAR for one name - or None.

    The filing's own document is fetched to get the catalyst LINE: a press-release
    exhibit's first sentence is the headline ("PIVOT-006 Phase 3 Registrational
    Trial Demonstrates Unprecedented Improvement in Recurrence-Free Survival"), and
    when there is no exhibit the ITEM NUMBERS carry the classification ("filed an
    8-K on 2026-11-16 (Item 3.01 - Failure to Satisfy a Continued Listing Rule)").
    """
    filings = edgar_filings(ticker, cutoff, ciks=ciks)
    if not filings:
        return None
    best = None
    for f in filings:
        # The strongest filing for a MOVE: an 8-K with items (an event), then a
        # 6-K (a foreign issuer's report), then a periodic report, then an
        # offering document.
        rank = (0 if f["items"] else (1 if f["form"].startswith("6-K") else
                                      (2 if f["form"].startswith(("10-", "20-")) else 3)))
        if best is None or rank < best[0]:
            best = (rank, f)
        if rank == 0:
            break
    if best is None:
        return None
    f = best[1]
    why = None
    accn = (f.get("accn") or "").replace("-", "")
    # THE PRESS RELEASE FIRST. The filing's primary document is a cover page;
    # the EX-99.1 exhibit is the press release, and its first line IS the catalyst.
    if accn:
        exhibit = _edgar_exhibit(f["cik"], accn)
        if exhibit:
            why = _edgar_headline(exhibit)
    if not why and accn and f.get("doc"):
        doc = _http_get(EDGAR_ARCHIVE_URL.format(cik=f["cik"], accn=accn, name=f["doc"]),
                        headers={"User-Agent": EDGAR_UA}, timeout=30)
        why = _edgar_headline(doc) if doc else None
    if not why:
        # No exhibit and no usable document: the filing itself is the cause, and
        # its ITEM NUMBERS are the classification.
        descs = [f"{i} ({EDGAR_ITEMS[i][0]})" for i in f["items"] if i in EDGAR_ITEMS]
        if descs:
            why = (f"filed a {f['form']} with the SEC on {f['date']} — "
                   + "; ".join(descs[:3]))
        else:
            why = f"filed a {f['form']} with the SEC on {f['date']}"
    cat = "other"
    for i in f["items"]:
        if i in EDGAR_ITEMS:
            cat = EDGAR_ITEMS[i][1]
            break
    if cat == "other":
        cat = infer_cat(why)
    return {"why": why, "date": f["date"], "url": f["index_url"], "cat": cat,
            "form": f["form"], "items": f["items"]}





def pm_notional(pr):
    """The DOLLAR behind a pre-market print: shares x price.

    The tape is a tape of MOVERS, and a mover is measured in money, not in percent.
    The share floor keeps a QUOTE out; this number is what tells a consumer which of
    the survivors was real. Measured on the 2026-11-13 tape: of the board's 15 rows,
    10 sat on under $3M of pre-market notional and only 5 on $5M or more - so the
    board's top was, that day, a thin-money board.
    """
    try:
        return round(float(pr.get("volume") or 0) * float(pr.get("price") or 0), 2)
    except Exception:
        return None


def sign_score(text):
    """The direction-word score of a catalyst text: (positive hits, negative hits).

    POSITIVE = a cause that should push the stock UP (a beat, an approval, a raise).
    NEGATIVE = a cause that should push it DOWN (a miss, a cut, a resignation).

    Only the text BEFORE the hedge clause is read - see SIGN_HEDGE.
    """
    t = str(text or "").lower()
    m = SIGN_HEDGE.search(t)
    if m:
        t = t[:m.start()]
    pos = sum(1 for w in SIGN_POS if re.search(r"\b" + re.escape(w), t))
    neg = sum(1 for w in SIGN_NEG if re.search(r"\b" + re.escape(w), t))
    return pos, neg


def sentiment_conflict(sentiment, pct):
    """True when the provider's OWN sentiment for the ticker contradicts the move.

    The provider's `sentiment` is EXACT for that ticker - it is the provider's own
    judgement of the story - where the direction-word probe over the prose is a
    guess. So a row that carries a sentiment is judged by it, and the word probe is
    the fallback for a router or a chatter catalyst that carries none.

    None when there is no usable opinion (no sentiment, or no move to compare).
    """
    s = str(sentiment or "").lower()
    if s not in ("positive", "negative"):
        return None
    if pct is None:
        return None
    try:
        p = float(pct)
    except Exception:
        return None
    if p == 0:
        return None
    return (s == "positive") != (p > 0)


def sign_conflict(text, pct):
    """True when the catalyst's direction contradicts the move's direction.

    None when there is nothing to compare (no number, or no text).

    TWO GUARDS, both earned on real data:
      * a MARGIN is required. A catalyst can carry both directions - "sold off
        despite a strong Q3 beat" - and a score of zero or one is no evidence of a
        contradiction;
      * a MATERIAL move is required. A row that did not move (|%| below the
        band's own width) has no direction to contradict.

    Measured against every catalyst on the 2026-11-12 and 2026-11-13 tapes, this
    flags exactly the rows whose published cause does not explain the move
    (DGII -20.50% on "beat Q4 earnings expectations"; ONDS -5.41% on "stronger
    revenue outlook") and nothing else - it stays silent on LUNR +17.82%, whose
    negative words all belong to the hedge clause, and on AMD +3.01% and
    AVGO +3.28%, whose negative words are about a DIFFERENT company.
    """
    if pct is None or not text:
        return None
    try:
        p = float(pct)
    except Exception:
        return None
    if abs(p) < BAND_PCT:
        return None
    pos, neg = sign_score(text)
    score = pos - neg
    if abs(score) < SIGN_MARGIN:
        return False
    return (score > 0) != (p > 0)


def article_catalyst(ticker, cutoff, limit=8, name=None):
    """The provider's TICKER-SCOPED insight for this company, as a dated catalyst.

    Every article carries `insights`: a per-ticker entry with a `sentiment` and a
    one-clause `sentiment_reasoning`. THAT entry is the catalyst - not the headline.

    WHY THE INSIGHT AND NOT THE HEADLINE. Measured 2026-11-13 23:14 ET: the newest
    headline for SST (System1, -38.92%) was "NIQ Global Intelligence plc (NIQ) Q3
    Earnings and Revenues Surpass Estimates" - a story about a DIFFERENT company,
    and a POSITIVE one, on a row that fell 39%. The provider tags that article to
    both tickers, so the article's `tickers` list does NOT exclude it. But the
    article's `insights` carry a SEPARATE entry per ticker, and the SST entry
    reads "Expected to post a quarterly loss of $1.30 per share with a 43.5%
    year-over-year deterioration, and revenues projected to decline 50.7% from the
    year-ago quarter" - at `sentiment: negative`, which is the direction of the
    move. The insight is the ticker-scoped, direction-scoped explanation; the
    headline is neither.

    So the catalyst is the insight for the REQUESTED ticker (matched EXACTLY, so a
    "SST.WS" warrant entry cannot pass for "SST"), and the direction comes from the
    provider's own `sentiment` - which is exact, where a direction-word probe over
    the prose is a guess.
    """
    articles, ferr = fetch_articles(ticker, limit=limit)
    want = (ticker or "").upper()
    dated = []
    for a in articles:
        dt = _parse_iso(a.get("published_utc"))
        if dt is None:
            continue
        if cutoff is not None and dt > cutoff:
            continue
        ins = None
        for i in (a.get("insights") or []):
            if str(i.get("ticker") or "").upper() == want:
                ins = i
                break
        if ins is None:
            # No insight scoped to THIS ticker: the article is about other companies
            # (the provider tags multi-company articles to every ticker in them), so
            # it is not this company's cause.
            continue
        dated.append((dt, a, ins))
    if not dated:
        return {"title": None, "date": None, "url": None, "freshest": None,
                "articles": [], "in_window": False, "error": ferr,
                "sentiment": None}
    dated.sort(key=lambda p: p[0], reverse=True)
    dt, a, ins = dated[0]
    age = (cutoff.date() - dt.date()).days if cutoff is not None else 0
    why = (ins.get("sentiment_reasoning") or "").strip() or (a.get("title") or "").strip()
    return {"title": why or None,
            "date": _iso_z(dt), "url": a.get("article_url"), "freshest": _iso_z(dt),
            "articles": [(d, art) for d, art, _ in dated],
            "in_window": age <= CATALYST_MAX_AGE_DAYS,
            "error": ferr, "sentiment": ins.get("sentiment")}


def _router_error(g):
    """The router's failure for ONE name, as a short countable string.

    It is kept apart from the article feed's error on purpose: they are different
    legs with different causes, and a ledger that folds them together cannot tell
    the reader WHICH leg failed. Measured 2026-11-17: the 2026-11-16 08:30
    checkpoint had 10 article errors and 13 router refusals, and the run reported
    ONE distinct error - so the reply said `errors: 2` (one provider error plus
    one coverage degradation) while thirteen published movers had been stripped of
    their explanations by the router. The number was measured, but it was
    measuring the wrong leg.
    """
    if not g:
        return "router_missing"
    err = g.get("error")
    if err and err != "router_refused":
        return f"router:{err}"
    if err == "router_refused":
        extra = g.get("refusal") or g.get("tool_used") or "no_answer"
        return f"router:refused:{str(extra)[:60]}"
    return "router_failed"


def resolve_catalysts(pool, cutoff, budget, names=None, pcts=None, caps=None):
    """The catalyst pipeline, SEGMENT-AWARE (2026-11-30).

    Returns {ticker: result}, where a result carries the catalyst and its proof:
      why     - the catalyst text
      date    - the article's publication stamp, or None
      url     - the article, so the claim can be checked
      conf    - the confidence token this cause earns (see the rules below)
      src     - the row's provenance after the catalyst is applied
      tool    - which provider produced it
      origin  - "article" | "router" | "stale" | "none"
      ref     - the router's evidence string, when the router produced it

    THE ORDER IS THE POINT, AND IT IS NOW SEGMENT-AWARE.

    * A SMALL CAP (< $50M, measured by the scanner's own `market_cap_basic`) goes to
      SEC EDGAR FIRST. EDGAR is free, dated and checkable; the news vendor's index is
      a hole for this segment. Measured 2026-11-30: CBIO's newest article was
      2026-07-30, AEHL's 2026-07-06, MNDR's 2026-05-06 and ZYN had none at all - so
      the metered leg could not have dated them however healthy it was, while EDGAR
      dated three of the board's movers for free.
    * A LARGE CAP (or a name whose cap the scanner did not report) keeps the order it
      always had: the ARTICLE FEED first, because the vendor indexes it well and its
      headline is a better catalyst than a filing.
    * THE ROUTER is last, as always, and only for a name neither leg dated.

    THE METERED LEG IS BOUNDED. The article feed costs 200 credits a name and runs on a
    SHARED key; the capture now caps the number of names it will ask about, and it
    reads the provider's own stated budget (`_meta.rateLimit`) instead of discovering
    the wall. EDGAR-first SHRINKS the pool that reaches the metered leg, so the bound
    costs reach rather than granting it.

    THE CONFIDENCE RULES, in one place:
      * an article catalyst is dated, in-window, checkable AND its direction agrees
        with the move -> "high"; if the direction cannot be confirmed -> "medium";
        and a CONTRADICTED one is demoted to "low" and flagged (see sign_conflict);
      * a router catalyst keeps the router's own confidence, but only while it is
        DATED and in-window - an undated cause is "low", and a stale one is
        DROPPED (the cause goes, the price stays);
      * a retail-chatter cause is "low" - it has no date and no URL, so it cannot
        be a verified cause however loudly it is phrased.
    """
    names = names or {}
    pcts = pcts or {}
    caps = caps or {}
    pool = [t for t in pool if t]
    if not pool:
        return {}
    # THE SEGMENT (2026-11-30). The news vendor's ticker index is a HOLE for the
    # small-cap segment, and SEC EDGAR is both free and dated, so the SMALL-CAP SEGMENT
    # goes to EDGAR FIRST and the metered feed is only asked about a name EDGAR could
    # not date. The segment comes from `market_cap_basic`, which rides the band pull -
    # ZERO extra requests.
    #
    # An UNKNOWN cap is treated as LARGE: the feed stays the first call for it, exactly
    # as before this build. The switch is only for a name the scanner MEASURED as small.
    def _cap(t):
        v = caps.get(t)
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    small = []
    for t in pool:
        c = _cap(t)
        if c is not None and 0 < c < EDGAR_FIRST_CAP:
            small.append(t)
    small_set = set(small)

    # PHASE A - SEC EDGAR, for the SMALL-CAP SEGMENT. It is free, dated, checkable, and
    # it has no metered provider behind it, so it is the cheapest way to date a name in
    # the segment the vendor does not index. Measured 2026-11-17: of the thirteen
    # nano-cap movers the vendor could not explain, EIGHT had a catalyst-bearing filing
    # inside the window.
    edg = {}
    if small:
        ciks = edgar_ticker_ciks()
        with _cf.ThreadPoolExecutor(max_workers=EDGAR_WORKERS) as ex:
            edg = dict(zip(small,
                           ex.map(lambda t: edgar_catalyst(t, cutoff, ciks), small)))

    # PHASE B - the METERED article feed, for the names EDGAR has not dated. It is
    # BOUNDED twice over: by ARTICLE_BUDGET names, and by the provider's own stated
    # budget when it has told us. Measured 2026-11-30 08:30 ET: the feed failed on 15 of
    # the 20 pool names with ONE identical error string, and the capture could not say
    # why, because it kept only a count. The provider states its own budget on every
    # answer; the capture reads it and spends inside it.
    dated_by_edgar = set(t for t in pool if (edg.get(t) or {}).get("why"))
    need_article_all = [t for t in pool if t not in dated_by_edgar]
    article_skipped = ""
    rem = PROVIDER_BUDGET.get("remaining")
    if need_article_all and isinstance(rem, (int, float)) and rem <= ARTICLE_BUDGET_RESERVE:
        article_skipped = ("provider budget exhausted "
                           f"(remaining={rem} <= reserve={ARTICLE_BUDGET_RESERVE})")
        need_article = []
    else:
        need_article = need_article_all[:ARTICLE_BUDGET]
    art = {}
    if need_article:
        # THE LEG RUNS IN CHUNKS, AND THE BUDGET IS RE-READ BETWEEN THEM. The provider's
        # own `remaining` is only known once a call has answered, so a single up-front
        # check can only see what the PREVIOUS run left. Measured 2026-11-30 10:45 ET:
        # the provider's budget stood at 5 of 200 - and the 08:30 fire that morning had
        # failed 15 of its 20 names against exactly that wall. So the leg asks in small
        # chunks and asks the provider again before each one: the overshoot is bounded
        # by ONE chunk, and the capture stops while there is still budget to keep.
        chunks = [need_article[i:i + ARTICLE_WORKERS]
                  for i in range(0, len(need_article), ARTICLE_WORKERS)]
        for chunk in chunks:
            rem = PROVIDER_BUDGET.get("remaining")
            if isinstance(rem, (int, float)) and rem <= ARTICLE_BUDGET_RESERVE:
                article_skipped = (
                    (article_skipped + "; ") if article_skipped else "") + (
                    f"provider budget exhausted after {len(art)} name(s) "
                    f"(remaining={rem} <= reserve={ARTICLE_BUDGET_RESERVE})")
                break
            with _cf.ThreadPoolExecutor(max_workers=ARTICLE_WORKERS) as ex:
                art.update(dict(zip(chunk,
                                    ex.map(lambda t: article_catalyst(t, cutoff), chunk))))

    # PHASE C - SEC EDGAR for the LARGE-CAP names the feed could not date. The small
    # caps already had their EDGAR turn in PHASE A; asking again would spend a second
    # request on a filing that was not there.
    need_edgar = [t for t in pool
                  if t not in small_set and not (art.get(t) or {}).get("in_window")]
    if need_edgar:
        ciks = edgar_ticker_ciks()
        with _cf.ThreadPoolExecutor(max_workers=EDGAR_WORKERS) as ex:
            edg.update(dict(zip(need_edgar,
                                ex.map(lambda t: edgar_catalyst(t, cutoff, ciks), need_edgar))))

    # PHASE D - the router, only for the names NEITHER the feed nor EDGAR dated, and
    # never more than the budget.
    need = [t for t in pool
            if not (art.get(t) or {}).get("in_window")
            and not (edg.get(t) or {}).get("why")][:budget]
    with _cf.ThreadPoolExecutor(max_workers=CATALYST_WORKERS) as ex:
        gnd = dict(zip(need, ex.map(lambda t: call_grounded(t, names.get(t)), need)))

    PIPELINE_STATS.update({
        "pool": len(pool),
        "small": len(small),
        "edgar_first": len(dated_by_edgar),
        "article_candidates": len(need_article_all),
        "article_asked": len(need_article),
        "article_budget": ARTICLE_BUDGET,
        "article_skipped": article_skipped,
        "provider_limit": PROVIDER_BUDGET.get("limit"),
        "provider_remaining": PROVIDER_BUDGET.get("remaining"),
        "provider_reset": PROVIDER_BUDGET.get("resetAt"),
    })

    out = {}
    for t in pool:
        a = art.get(t) or {}
        if a.get("in_window") and a.get("title"):
            # The headline is the provider's OWN record of what happened: dated,
            # checkable, and its direction is measurable. It earns "high" when it
            # agrees with the move and the move is material; "medium" when the
            # direction cannot be confirmed. A headline that points the OTHER way
            # is demoted and flagged by sign_conflict().
            pct = pcts.get(t)
            agree = sentiment_conflict(a.get("sentiment"), pct)
            try:
                material = pct is not None and abs(float(pct)) >= BAND_PCT
            except Exception:
                material = False
            if agree is True:
                # The provider's own sentiment for this ticker contradicts the move.
                conf = "low"
            elif agree is False and material:
                conf = "high"
            else:
                conf = "medium"
            out[t] = {"why": a["title"], "date": a["date"], "url": a.get("url"),
                      "conf": conf, "src": "pipeworx", "tool": "polygon_io_news",
                      "origin": "article", "ref": a.get("url"), "error": a.get("error"),
                      "sentiment": a.get("sentiment")}
            continue
        # PHASE B - A FILING. The provider's index had nothing in-window for this
        # name, and SEC EDGAR did: a dated, checkable document, with the filing's
        # own item numbers as the classification. It is the FIRST choice when it
        # exists, because it carries a DATE (the router's answer usually does not)
        # and the press-release exhibit carries the headline itself.
        e = edg.get(t) or {}
        if e.get("why"):
            out[t] = {"why": e["why"], "date": e["date"], "url": e.get("url"),
                      "conf": "medium", "src": "pipeworx", "tool": "sec_edgar",
                      "origin": "edgar", "ref": e.get("url"), "error": a.get("error"),
                      "sentiment": None, "cat": e.get("cat")}
            continue
        g = gnd.get(t) or {}
        if not (g.get("answer") and not g.get("refusal")):
            out[t] = {"why": None, "date": None, "url": None, "conf": "low",
                      "src": "scanner", "tool": None, "origin": "none", "ref": None,
                      "error": a.get("error"),
                      # THE ROUTER'S FAILURE IS ITS OWN FACT, and it used to be
                      # invisible. The row recorded the ARTICLE's error (or none),
                      # so a checkpoint in which the router refused on every name
                      # reported the article feed's error and NOTHING about the
                      # router - and thirteen names lost their explanation to a
                      # provider hiccup while the reply's `errors:` number did not
                      # move. A name that lost its cause to a FAILURE must not be
                      # published as a name that has no news.
                      "router_error": _router_error(g)}
            continue
        nd, nurl, freshest = resolve_news_date(t, g["answer"], cutoff, a.get("articles"))
        conf = "high" if (g.get("confidence") or 0) >= 0.7 else "medium"
        fresh = _parse_iso(freshest)
        if fresh is None:
            # No dated evidence for this company at all. Keep the cause, but stop
            # claiming to know when it broke and stop calling it high confidence:
            # an undated cause is a weaker claim, not a false one.
            nd = nurl = None
            conf = "low"
        elif (cutoff.date() - fresh.date()).days > CATALYST_MAX_AGE_DAYS:
            # STALE. The newest thing the provider holds for this company is older
            # than the window, so this answer cannot be describing today's move
            # however confident it sounds. Drop the cause, keep the price.
            out[t] = {"why": None, "date": None, "url": None, "conf": "low",
                      "src": "scanner", "tool": None, "origin": "stale", "ref": None,
                      "error": a.get("error")}
            continue
        else:
            # The gate above proved the provider HOLDS something newer than the
            # window for this company. It did NOT prove that the article this answer
            # matched IS that newer thing: the match is textual, so it can land on a
            # months-old article from the same company. Publishing that stamp as
            # "when it broke" is the ARWR defect in a new costume - measured
            # 2026-11-11 08:30 ET, NOVT carried a catalyst dated 2026-02-22 (262 days
            # old) while the provider held a fresh article for Novanta. A date we
            # cannot vouch for is not a date: keep the cause, drop the stamp, demote.
            nd_dt = _parse_iso(nd) if nd else None
            if nd_dt is not None and (cutoff.date() - nd_dt.date()).days > CATALYST_MAX_AGE_DAYS:
                nd = nurl = None
                conf = "low"
        out[t] = {"why": g["answer"], "date": nd, "url": nurl, "conf": conf,
                  "src": "pipeworx", "tool": g.get("tool_used"), "origin": "router",
                  "ref": g.get("evidence"), "error": a.get("error")}
    return out


def published_movers(rows, top_n=MOVERS_TABLE_N):
    """THE MOVERS THE BOARD PUBLISHES - the rows the reader actually reads.

    The digest publishes its top `top_n` rows by |%| (the renderer's TOP_N, 15),
    and this returns the MOVERS among them: the ones that carry a pre-market
    price. A row with no price is a catalyst without a move - the board sorts it
    last by design and says so in its own footer - so it is not a mover and it is
    not in the denominator of the gated metric.

    THE ORDERING IS THE DIGEST'S ORDERING. Both the capture's catalyst pool and
    the digest's table are ranked by |%| descending (ties broken by ticker), so
    the pool the budget is spent on and the table the reader reads are the same
    names in the same order - which is what makes the floor REACHABLE: a budget
    spent on the published movers explains rows the reader can see.
    """
    def key(r):
        try:
            p = abs(float(r.get("pct")))
        except Exception:
            p = -1.0
        return (-p, str(r.get("ticker", "")))
    top = sorted(rows, key=key)[:top_n]
    return [r for r in top if r.get("pct") is not None]


def build(date_str, checkpoint, top_n=8):
    tr = call_trending()
    tm = call_top_movers()
    tm_dn = call_top_movers(category="losers")
    # THE BAND: today's actual pre-market movers, in two disjoint halves.
    band = call_scanner_band()
    band_error = band.get("error")
    if "error" in tr and "error" in tm and band_error:
        return {"error": f"every source failed: trending={tr.get('error')} "
                         f"movers={tm.get('error')} band={band_error}"}
    trending = {r["ticker"]: r for r in (tr.get("rows") or [])}
    movers = tm.get("movers") or {}
    band_rows = band.get("rows") or {}
    # The decliners are the DISJOINT other half of the same movers scan (a name cannot be
    # both a top gainer and a top loser), so merging the two halves can never put two
    # prices on one record. Measured 2026-11-09: the gainers-only default missed IRTC
    # -30.7%, DKNG -21.3% and AXON -18.2% -- the biggest pre-open decliners of the day.
    for _tk, _m in (tm_dn.get("movers") or {}).items():
        movers.setdefault(_tk, _m)

    # Names the tape should carry: trending names that also moved, plus the top movers.
    def liquid(m):
        if not m:
            return False
        px = m.get("price")
        dv = (px or 0) * (m.get("volume") or 0)
        return (px or 0) >= MIN_PRICE and dv >= MIN_DOLLAR_VOL

    def pm_shares(r):
        """The size of the pre-market print, in shares. A print of fewer than
        MIN_PM_SHARES shares is a QUOTE, not a market, and the tape does not carry it."""
        try:
            return float(r.get("volume") or 0)
        except (TypeError, ValueError):
            return 0.0

    candidates = []
    seen = set()
    # 1. THE BAND FIRST. It is today's tape: the names the brief publishes are the names
    # the tape carries. Ranked by the ABSOLUTE move, not by change_pct: the grounded-call
    # budget is finite and must reach the biggest movers in BOTH directions. Ranking by
    # change_pct puts every decliner behind every gainer, so the worst pre-open loser
    # never gets a catalyst.
    for tk, r in sorted(band_rows.items(), key=lambda kv: -abs(kv[1].get("pct") or 0)):
        if tk in seen:
            continue
        seen.add(tk)
        candidates.append(tk)
    # 2. The retail chatter signal, for the names that are being watched before they gap.
    for tk in trending:
        if tk not in seen:
            seen.add(tk)
            candidates.append(tk)
    # 3. The movers scan's liquid names - YESTERDAY's movers, which the band cannot see
    #    because they have not moved today yet. They keep the old floor (price and dollar
    #    volume of the last completed session), because their pre-market print is what
    #    the band and the scanner decide, not the movers data.
    for tk, m in sorted(movers.items(), key=lambda kv: -abs(kv[1].get("change_pct") or 0)):
        if tk in seen or not liquid(m):
            continue
        seen.add(tk)
        candidates.append(tk)

    # THE PRE-MARKET PRINT. The movers scan (calls 2 and 3) ranks by the last COMPLETED
    # session's move, so before the open it names YESTERDAY's movers and carries
    # YESTERDAY's closes. The tape is about the session that is about to open, so the
    # numbers come from the scanner's `premarket_*` columns for THIS session.
    #
    # The band rows are ALREADY priced - they come from the same pull that chose them -
    # so only the names the band did not cover are asked for. One call for that
    # remainder. A name the scanner does not carry has NO pre-market print, and the tape
    # must not invent one: it keeps a NULL number and is published as a narrative row,
    # exactly like a trending-only name.
    leftovers = [tk for tk in candidates if tk not in band_rows]
    pm = call_scanner_premarket(leftovers)
    pm_rows = dict(band_rows)
    pm_rows.update(pm.get("rows") or {})
    pm_error = pm.get("error")
    priced_candidates = sum(1 for tk in candidates if tk in pm_rows)

    # ------------------------------------------------------------------
    # THE ANCHOR GUARD (2026-11-26).
    #
    # Before the capture spends a single metered catalyst call, it checks that the
    # scanner's PRE-MARKET SESSION is live: the reference close implied by the tape's
    # own numbers must match the scanner's own `close` column, published in the same
    # response.
    #
    # A stale anchor means every move on the tape is measured from the wrong base.
    # Measured on 2026-11-26 (Thanksgiving, the NYSE closed): 242 of 242 tickers
    # shared the PREVIOUS tape's implied reference, 62% of the priced rows were wrong
    # by more than a point, 15.3% had a flipped sign, and the worst was off by 177
    # points. The band was 168 up / 951 down - 85% decliners - which is an artifact of
    # that stale base, not a market.
    #
    # So the capture FAILS CLOSED here: a marker, no tape. It is not a quiet tape and
    # it is not a loud error - it is a checkpoint that declined, with a trail.
    # ------------------------------------------------------------------
    anchor = anchor_health(pm_rows)
    anchor_mode = "aligned"
    roll = None
    if anchor.get("stale"):
        # ------------------------------------------------------------------
        # THE ANCHOR DISAGREES. That is true in TWO states, and confusing them
        # is what made this routine skip every weekday:
        #
        #  * the market is SHUT - the scanner never rolled its pre-market session
        #    forward, so the moves are measured from the wrong base and the tape
        #    must NOT be written (Thanksgiving, 2026-11-26).
        #  * the market is OPEN and the REGULAR session has started - the scanner
        #    rolled its `close` column to the LIVE price and froze the pre-market
        #    columns at their last values. The moves are measured against the TRUE
        #    previous close and the tape SHOULD be written (2026-11-27 09:50 ET,
        #    twenty minutes after the open).
        #
        # The probe settles it with the scanner's own figures: a SETTLED close does
        # not move and a LIVE price does. No calendar, no second source, and a
        # SHUT market is still refused - the probe only decides which of the two
        # wrong-looking states the capture is standing in.
        # ------------------------------------------------------------------
        roll = probe_session_roll(band_rows)
        if not roll.get("live_session"):
            detail = "; ".join(anchor.get("offenders") or [])
            cause, cause_text = stale_anchor_cause(date_str)
            reason = (f"{cause_text} - the scanner's pre-market anchor is stale: "
                      f"{anchor['matched']}/{anchor['checked']} priced rows match the "
                      f"scanner's own close (floor {ANCHOR_MATCH_FLOOR:.0%}); the roll "
                      f"probe confirms it: {roll.get('live', 0)}/{roll.get('checked', 0)} "
                      f"sampled names moved in {roll.get('window_s', 0)}s, and a settled "
                      f"close does not move")
            if detail:
                reason += f" [{detail}]"
            # `market_closed` stays the machine flag (exit 3, the .SKIPPED.md marker, the
            # checker's token); `closed_cause` says which of the states it really was.
            return {"error": f"market_closed: {reason}",
                    "market_closed": True,
                    "closed_cause": cause,
                    "reason": reason,
                    "anchor": anchor,
                    "roll": roll,
                    "band_up": band.get("up"), "band_down": band.get("down"),
                    "band_total": band.get("total"),
                    "errors": [f"market_closed: {reason}"]}
        # THE REGULAR SESSION IS OPEN. The scanner's `close` is a LIVE price, not the
        # close the pre-market move was measured against, so the tape's anchor is the
        # provider's own implied reference - the close the move was really measured
        # from. The scanner's published close rides on the row too, so the gate can
        # SEE that the two disagree (which is what "rolled" means) and can check the
        # tape without re-fetching anything.
        anchor_mode = "rolled"
        for _tk, _r in pm_rows.items():
            _pct, _px = _r.get("pct"), _r.get("price")
            try:
                _implied = float(_px) / (1.0 + float(_pct) / 100.0)
            except (TypeError, ValueError, ZeroDivisionError):
                continue
            _r["ref_scanner_close"] = _r.get("ref_close")
            _r["ref_close"] = _implied
    # EVERY priced row states which state it was written in, and carries the scanner's
    # own published close beside the anchor. In the ALIGNED state the two are the same
    # figure; in the ROLLED state they differ - and that difference is the evidence.
    for _tk, _r in pm_rows.items():
        _r.setdefault("ref_mode", anchor_mode)
        _r.setdefault("ref_scanner_close", _r.get("ref_close"))

    # Re-order the candidates by THIS session's absolute pre-market move. The
    # grounded-call budget is finite and is spent in this order, so the order must follow
    # the session the tape is about: ranked by the movers scan's move (the last COMPLETED
    # session's), the budget would go to the previous session's biggest movers and
    # today's would never get a catalyst. Names with no pre-market print keep their place
    # after every priced name - they are narrative rows, and a narrative row does not
    # compete for a grounded call.
    if pm_rows:
        candidates.sort(key=lambda tk: (-abs((pm_rows.get(tk) or {}).get("pct") or 0), tk))

    # THE CATALYST POOL - the names in contention for a dated cause, biggest mover
    # first. The pool is the CHEAP pass (one article fetch each), so it is wider
    # than the router budget; the router budget stays `top_n` and is spent only on
    # pool names the feed could not date.
    run_dt = datetime.datetime.now(_et())
    pool_n = max(CATALYST_POOL_MULT * top_n, top_n)
    pool = [tk for tk in candidates if tk in pm_rows][:pool_n]
    pool_names = {}
    for tk in pool:
        pool_names[tk] = ((pm_rows.get(tk) or {}).get("name")
                          or (movers.get(tk) or {}).get("name")
                          or (trending.get(tk) or {}).get("name"))
    pool_pcts = {tk: (pm_rows.get(tk) or {}).get("pct") for tk in pool}
    # THE SEGMENT SIGNAL for the catalyst pipeline (2026-11-30): the scanner's own
    # `market_cap_basic`, carried on the band rows from the SAME pull that priced them.
    pool_caps = {tk: (pm_rows.get(tk) or {}).get("market_cap") for tk in pool}
    cats = resolve_catalysts(pool, run_dt, top_n, pool_names, pool_pcts, pool_caps)

    rows = []
    stale_dropped = []          # names whose catalyst was rejected as too old
    thin_dropped = []           # names whose pre-market print was a quote, not a market
    empty_dropped = []          # names that carried neither a number nor a cause
    for tk in candidates:
        mv = movers.get(tk)
        trr = trending.get(tk)
        # A band name is on the tape because it MOVED TODAY, even when the movers scan
        # has never heard of it and no one is tweeting about it.
        if not mv and not trr and tk not in band_rows:
            continue
        # THE QUOTE FLOOR. A pre-market print of fewer than MIN_PM_SHARES shares is one
        # seller, not a market, and the tape is a tape of MOVERS. The name is dropped
        # rather than published with a number that means nothing.
        if tk in pm_rows and pm_shares(pm_rows[tk]) < MIN_PM_SHARES:
            thin_dropped.append(tk)
            continue
        # ONE capture instant per row: it stamps the row AND bounds the article
        # search, so a catalyst can never post-date the record that carries it.
        row_dt = datetime.datetime.now(_et())
        # THIS session's pre-market print. `pm` is the only source of a pre-market
        # number, so a row without one carries NO number - it is a narrative row, never a
        # mover carrying yesterday's close.
        pr = pm_rows.get(tk)
        if pr:
            rec = {
                "ts": row_dt.isoformat(timespec="seconds"),
                "src": "scanner",
                "ticker": tk,
                "name": pr.get("name") or (mv or {}).get("name") or (trr or {}).get("name"),
                "pct": pr.get("pct"),
                "price": pr.get("price"),
                "cat": infer_cat((trr or {}).get("why")),
                "why": (trr or {}).get("why"),
                # THE GUIDANCE CHANGE the move was priced against (2026-12-02).
                # None when the catalyst text names no explicit prior and new
                # guided figure - the honest answer, not a zero.
                "guidance_delta_pct": guidance_delta_pct((trr or {}).get("why")),
                "ref": None,
                # A RETAIL NARRATIVE IS NOT A VERIFIED CAUSE. The chatter summary has
                # no publication stamp and no article behind it, so it can never earn
                # more than "low" however loudly it is phrased. Measured on the
                # 2026-11-12 tape: 10 of the 12 "high" rows were exactly this - a
                # stocktwits reason, undated and uncheckable.
                "conf": "low",
                "trending_ts": (trr or {}).get("ts"),
                "trending_score": (trr or {}).get("score"),
                "volume": pr.get("volume"),
                "exchange": pr.get("exchange"),
                # THE ANCHOR: the close this move was measured against, straight from
                # the scanner. It rides on the row so the GATE can check the tape
                # afterwards: a tape whose implied reference disagrees with its own
                # anchor is a tape of invented moves, and the gate must be able to see
                # that without re-fetching anything.
                "ref_close": pr.get("ref_close"),
                # WHICH STATE the capture was in when it wrote this row. `aligned` =
                # the scanner's `close` WAS the previous close and the anchor is the
                # scanner's own figure. `rolled` = the regular session was already
                # open, so the scanner's `close` was a LIVE price and the anchor is
                # the provider's implied reference instead.
                "ref_mode": pr.get("ref_mode") or "aligned",
                # The scanner's PUBLISHED close, beside the anchor. In the aligned
                # state it is the same figure; in the rolled state it is the live
                # price, and the gap between the two IS the evidence that the
                # session rolled - so the gate can check it offline.
                "ref_scanner_close": pr.get("ref_scanner_close"),
                # The DOLLAR behind the print, and the sign probe's verdict.
                "pm_notional": pm_notional(pr),
                # WHICH SLOT wrote this row, and what its price is anchored to.
                "slot": _slot_and_anchor(row_dt, checkpoint)[0],
                "price_anchor": _slot_and_anchor(row_dt, checkpoint)[1],
                "sign_conflict": False,
                # The provider's own sentiment for this ticker, when it has one.
                "sentiment": None,
                # WHEN the catalyst broke, and the article it came from. Both are null
                # until a grounded catalyst is dated; see resolve_news_date().
                "news_date": None,
                "news_url": None,
            }
        else:
            # NO pre-market print for this name. It did not trade before the open, so
            # there is no number to publish. The row keeps its narrative (if any) and
            # carries no number at all - never the previous session's close.
            rec = {
                "ts": row_dt.isoformat(timespec="seconds"),
                "src": "stocktwits",
                "ticker": tk,
                "name": (mv or {}).get("name") or (trr or {}).get("name"),
                "pct": None,
                "price": None,
                "cat": infer_cat((trr or {}).get("why")),
                "why": (trr or {}).get("why"),
                "ref": None,
                "conf": "low",
                "trending_ts": (trr or {}).get("ts"),
                "trending_score": (trr or {}).get("score"),
                "volume": None,
                "exchange": (mv or {}).get("exchange"),
                # A narrative row carries no print, so it has no anchor either.
                "ref_close": None,
                "ref_mode": None,
                "ref_scanner_close": None,
                "pm_notional": None,
                "sign_conflict": False,
                "sentiment": None,
                "news_date": None,
                "news_url": None,
            }
        # THE CATALYST. The pool's results are already computed (the article feed
        # first, then the router, both in parallel), so applying one is a lookup -
        # not a 15-25s call in the middle of the row loop. A grounded catalyst is
        # only worth a call for a row that HAS a number: the catalyst explains a
        # MOVE, and a row with no pre-market print has no move to explain.
        cat = cats.get(tk)
        if cat and cat.get("origin") == "stale":
            # The provider's newest article for this company is older than the
            # window, so the cause cannot be today's news. It goes; the price stays.
            stale_dropped.append(tk)
        if cat and cat.get("why"):
            rec["why"] = cat["why"]
            rec["cat"] = cat.get("cat") or infer_cat(cat["why"])
            rec["ref"] = cat.get("ref")
            rec["conf"] = cat.get("conf") or "low"
            rec["src"] = cat.get("src") or "scanner"
            rec["grounded_tool"] = cat.get("tool")
            rec["news_date"] = cat.get("date")
            rec["news_url"] = cat.get("url")
            rec["sentiment"] = cat.get("sentiment")
        # THE SIGN PROBE. A cause that points the OTHER way is not an explanation of
        # this move, so it can never be published as a confident one. Measured on the
        # 2026-11-12 tape: DGII (-20.50%) carried "beat Q4 2026 earnings expectations"
        # at `conf: high` WITH a date - the price was right (the regular session closed
        # -11.72%), the cause was not.
        _conflict = (sentiment_conflict(rec["sentiment"], rec["pct"])
                     if rec.get("sentiment") else sign_conflict(rec["why"], rec["pct"]))
        if _conflict:
            rec["conf"] = "low"
            rec["sign_conflict"] = True
        # A ROW WITH NEITHER A NUMBER NOR A CAUSE IS NOT A ROW. It says nothing a
        # reader can use, and every consumer pays to carry it. Measured on the
        # 2026-11-12 tape: 11 of its 45 rows were exactly this.
        if rec["pct"] is None and not rec["why"]:
            empty_dropped.append(tk)
            continue
        rows.append(rec)
    # ------------------------------------------------------------------
    # THE MOVER COVERAGE MEASUREMENT - the GATED number.
    #
    #   mover_coverage = (published movers carrying a catalyst) / (published movers)
    #
    # Measured HERE, on the rows the capture actually wrote, over the SAME set the
    # digest publishes (see published_movers): the movers on the board the reader
    # reads. The whole-tape coverage is measured too and travels with it as
    # CONTEXT - a percentage over 164 rows says how wide the band was, not how
    # much of the board was explained.
    #
    # The breakdown says WHY the uncovered rows have no catalyst: a row with a
    # price and no cause is PRICE-ONLY (the grounded catalyst call did not
    # explain it), and a row with neither is NARRATIVE-ONLY (the trending
    # snapshot carried no reason for it).
    # ------------------------------------------------------------------
    total = len(rows)
    named = sum(1 for r in rows if r.get("why"))
    coverage = (named / total) if total else 0.0
    price_only = sum(1 for r in rows if not r.get("why") and r.get("pct") is not None)
    narrative_only = sum(1 for r in rows if not r.get("why") and r.get("pct") is None)
    # NOT `movers`: that name is the MOVERS SCAN's dictionary further up, and
    # `mover_count` in the run's report is the number of names THAT scan added.
    pub_movers = published_movers(rows)
    mv_total = len(pub_movers)
    mv_named = sum(1 for r in pub_movers if r.get("why"))
    mover_coverage = (mv_named / mv_total) if mv_total else None
    # NO MOVERS TABLE MEANS NO COVERAGE CLAIM. A checkpoint that cannot show an
    # explained mover cannot claim coverage, so an empty table is DEGRADED, not
    # "fine because there was nothing to explain".
    below_floor = (mover_coverage is None) or (mover_coverage < MOVER_COVERAGE_FLOOR)
    cov_detail = (f"{mv_named}/{mv_total} ({mover_coverage * 100:.0f}%) < floor "
                  f"{MOVER_COVERAGE_FLOOR * 100:.0f}%" if mover_coverage is not None
                  else "n/a — the digest published no movers table")
    errors = [e for e in (tr.get("error"), tm.get("error"), tm_dn.get("error"),
                          band_error, pm_error) if e]
    errors += sorted({c.get("error") for c in cats.values() if c.get("error")})
    # THE ROUTER'S FAILURES JOIN THE LEDGER (2026-11-17). They are a DISTINCT set
    # from the article feed's and they used to be invisible: a checkpoint whose
    # router refused on every name reported the article feed's error and nothing
    # else, so the reply's `errors:` number did not move and a degradation looked
    # like the market being quiet. A quiet tape with a loud error beats a
    # loud-looking tape with a silent one.
    errors += sorted({c.get("router_error") for c in cats.values() if c.get("router_error")})
    if below_floor:
        # A MOVER-COVERAGE DEGRADATION IS ONE ERROR. The tape was written, but the
        # movers the board publishes are priced and UNEXPLAINED, and the run must
        # say so: a quiet tape with a loud error beats a loud-looking tape with a
        # silent one. It is counted in the capture's OWN ledger, so the reply's
        # `errors:` number is measured rather than remembered - and never counted
        # twice.
        errors.append(f"mover_coverage_below_floor: {cov_detail}")
    return {"rows": rows, "as_of": tm.get("as_of"),
            "trending_count": len(trending), "mover_count": len(movers),
            "gainers": len(tm.get("movers") or {}), "losers": len(tm_dn.get("movers") or {}),
            # THE BAND: how many names today's pre-market tape held, and how many of
            # them the quote floor removed.
            "band_up": band.get("up"), "band_down": band.get("down"),
            "band_total": band.get("total"),
            "band_truncated": band.get("truncated") or [],
            "band_error": band_error,
            "thin_dropped": thin_dropped,
            # How many rows carry THIS session's pre-market print, and how many are
            # narrative-only because the name did not trade pre-market. These count the
            # rows the tape ACTUALLY carries: a name whose print was too thin to keep is
            # not a priced row, and saying otherwise would overstate the tape.
            "premarket_priced": sum(1 for r in rows if r.get("src") in ("scanner", "pipeworx")),
            "premarket_unprinted": sum(1 for r in rows if r.get("src") == "stocktwits"),
            "premarket_candidates_priced": priced_candidates,
            "premarket_error": pm_error,
            # THE ANCHOR'S OWN LEDGER: how many priced rows were checked against the
            # scanner's `close`, and how many agreed. A healthy run is ~100%; the
            # number is printed so the reply can say the tape's moves were VERIFIED
            # against the scanner's own close, and not merely asserted.
            "anchor_checked": anchor.get("checked"),
            "anchor_matched": anchor.get("matched"),
            "anchor_ratio": anchor.get("ratio"),
            "anchor_stale": anchor.get("stale"),
            # WHICH STATE the capture was in: `aligned` (the scanner's `close` WAS the
            # previous close) or `rolled` (the regular session was already open, so the
            # scanner's `close` was a live price and the anchor is the provider's
            # implied reference). The reply names it, and the board publishes it.
            "anchor_mode": anchor_mode,
            # THE ROLL PROBE's own ledger: how many sampled names moved between the two
            # samples. A settled close does not move, so this is what separates a SHUT
            # market from an OPEN one.
            "roll_live": (roll or {}).get("live"),
            "roll_checked": (roll or {}).get("checked"),
            "roll_live_session": (roll or {}).get("live_session"),
            "stale_dropped": stale_dropped,
            "thin_dropped": thin_dropped,
            "empty_dropped": empty_dropped,
            # THE CATALYST PIPELINE's own ledger, so the run reports what it spent.
            "catalyst_pool": len(pool),
            "article_errors": sum(1 for c in cats.values() if c.get("error")),
            # THE ARTICLE LEG'S OWN REFUSAL REASONS (2026-11-30). A failure whose
            # REASON is known is a failure that can be acted on; the count alone left
            # the 2026-11-30 08:30 fire (15 of 20 names, ONE identical error string)
            # impossible to explain after the fact.
            "article_error_reasons": sorted({c.get("error") for c in cats.values()
                                             if c.get("error")}),
            "article_rate_limited": sum(1 for c in cats.values()
                                        if c.get("error") and _is_rate_error(c.get("error"))),
            "article_credit_blocked": sum(1 for c in cats.values()
                                          if c.get("error") and _is_credit_error(c.get("error"))),
            # WHAT THE SEGMENT-AWARE PIPELINE DID (2026-11-30).
            "pipeline_small": PIPELINE_STATS.get("small"),
            "pipeline_edgar_first": PIPELINE_STATS.get("edgar_first"),
            "pipeline_article_candidates": PIPELINE_STATS.get("article_candidates"),
            "pipeline_article_asked": PIPELINE_STATS.get("article_asked"),
            "pipeline_article_budget": PIPELINE_STATS.get("article_budget"),
            "pipeline_article_skipped": PIPELINE_STATS.get("article_skipped") or None,
            "provider_limit": PIPELINE_STATS.get("provider_limit"),
            "provider_remaining": PIPELINE_STATS.get("provider_remaining"),
            "provider_reset": PIPELINE_STATS.get("provider_reset"),
            # THE ROUTER'S OWN FAILURE COUNT - the second leg, counted on its own so
            # the reply can name WHICH leg failed instead of saying "provider error".
            "router_errors": sum(1 for c in cats.values() if c.get("router_error")),
            # A CREDIT FAILURE MUST APPEAR IN THE RUN'S ERRORS. The provider answers
            # an exhausted account with an error, and a caller that treats it as an
            # empty result publishes a tape with no catalysts and reports no error.
            "provider_errors": sorted({c.get("error") for c in cats.values()
                                        if c.get("error")}),
            "catalyst_dated": sum(1 for r in rows if r.get("news_date")),
            "catalyst_article": sum(1 for c in cats.values() if c.get("origin") == "article"),
            "catalyst_router": sum(1 for c in cats.values() if c.get("origin") == "router"),
            # THE FILING leg, counted on its own: the source of record for a US
            # listed issuer, and the leg that closed the nano-cap coverage gap.
            "catalyst_edgar": sum(1 for c in cats.values() if c.get("origin") == "edgar"),
            "sign_conflicts": sum(1 for r in rows if r.get("sign_conflict")),
            # THE GATED MEASUREMENT, and the counts that make it auditable.
            "mover_coverage": (round(mover_coverage, 4)
                               if mover_coverage is not None else None),
            "mover_coverage_named": mv_named,
            "mover_coverage_total": mv_total,
            "mover_coverage_floor": MOVER_COVERAGE_FLOOR,
            "mover_coverage_below_floor": below_floor,
            "mover_coverage_detail": cov_detail,
            # THE WHOLE-TAPE COVERAGE - CONTEXT ONLY. It is published, because it is
            # a fact about the band, but it is NOT the gated number: the gate is on
            # the movers the board publishes.
            "catalyst_coverage": round(coverage, 4),
            "catalyst_named": named,
            "catalyst_unexplained": total - named,
            "catalyst_price_only": price_only,
            "catalyst_narrative_only": narrative_only,
            "errors": errors}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--checkpoint")
    ap.add_argument("--out")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    now = datetime.datetime.now(_et())
    date_str = args.date or now.strftime("%Y-%m-%d")
    cp, slot_note = resolve_slot(args.checkpoint or now.strftime("%H%M"))
    if cp is None:
        # Fail closed with a MARKER, never with a phantom filename. The marker must NEVER
        # wear the tape's .jsonl name: cron #17 would parse it as tape and call every
        # line malformed.
        tape0 = args.out or f"/workspace/preopen-feed/{date_str}-{args.checkpoint}.jsonl"
        out0 = (tape0[:-6] if tape0.endswith(".jsonl") else tape0) + ".DEVIATION.slot.md"
        os.makedirs(os.path.dirname(out0), exist_ok=True)
        with open(out0, "w", encoding="utf-8") as fh:
            fh.write("# Pre-open catalyst capture — SLOT DEVIATION\n\n"
                     f"- **Reason:** {slot_note}\n"
                     f"- **Requested checkpoint:** {args.checkpoint}\n"
                     f"- **Tape:** none. No tape was written, because cron #17 merges the "
                     f"checkpoints by slot name and would never read an invented one.\n")
        print(f"preopen capture: SLOT DEVIATION — {slot_note} (marker: {out0})")
        return 0
    if slot_note:
        print(f"preopen capture: {slot_note}")

    if not os.environ.get("PIPEWORX_API_KEY") and not os.environ.get("XAI_API_KEY"):
        print("preopen capture: PIPEWORX_API_KEY unset — nothing written")
        return 0

    res = build(date_str, cp, args.top)
    if res.get("market_closed"):
        # THE MARKET-CLOSED TRAIL (2026-11-26).
        #
        # The capture DECLINED: the scanner's pre-market anchor is stale, so every
        # move it would have published was measured against the wrong close (measured
        # 2026-11-26: 15.3% of the priced rows came out with a FLIPPED sign). Fail
        # closed with a MARKER and NO tape.
        #
        # The marker wears the family's own .SKIPPED.md name, so the gate can validate
        # it (`--skipped`) and cron #17's consumer sees that the slot was SKIPPED
        # rather than missing. It must NEVER wear the tape's .jsonl name: the
        # consumer would parse it as tape and call every line malformed.
        #
        # EXIT CODE 3 = "declined, marker written". It is not 1 (a failed capture)
        # and not 0 (a successful one), so the procedure can branch on it.
        tape0 = args.out or f"/workspace/preopen-feed/{date_str}-{cp}.jsonl"
        marker = (tape0[:-6] if tape0.endswith(".jsonl") else tape0) + ".SKIPPED.md"
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("# Pre-open catalyst capture — SKIPPED\n\n"
                     f"- **Reason:** {res.get('reason')}\n"
                     f"- **Checkpoint:** {date_str}-{cp}\n"
                     f"- **Tape:** none. The capture wrote no tape, because every move "
                     f"on it would have been measured against the wrong close. The tape "
                     f"is intentionally absent — a missing tape is honest, a false one "
                     f"is not.\n")
        print(f"preopen capture: MARKET CLOSED — {res.get('reason')} (marker: {marker})")
        return 3
    if "error" in res:
        print(json.dumps(res))
        return 1

    lines = [json.dumps(r, ensure_ascii=False) for r in res["rows"]]
    body = "\n".join(lines) + ("\n" if lines else "")

    # THE GATED NUMBER, as the reply will carry it. An UNDEFINED metric (the board
    # published no movers table) prints as `n/a`, never as `0/0` - a percentage of
    # nothing is not a measurement, and `0/0` reads like a real one.
    _mc = res.get("mover_coverage")
    mv_str = (f"{res.get('mover_coverage_named')}/{res.get('mover_coverage_total')} "
              f"({_mc * 100:.0f}%)" if _mc is not None
              else "n/a - the digest published no movers table")
    mv_floor = float(res.get("mover_coverage_floor") or 0) * 100

    if args.dry_run:
        print(f"# dry run — {len(res['rows'])} rows, band={res.get('band_total')}, "
              f"movers={res['mover_count']}, "
              f"trending={res['trending_count']}, as_of={res.get('as_of')}, "
              f"premarket_priced={res.get('premarket_priced')}, "
              f"premarket_unprinted={res.get('premarket_unprinted')}, "
              f"mover_coverage={mv_str}, floor {mv_floor:.0f}%, "
              f"mover_coverage_degraded={'yes' if res.get('mover_coverage_below_floor') else 'no'}, "
              f"catalyst_coverage={res.get('catalyst_named')}/{len(res['rows'])} "
              f"({float(res.get('catalyst_coverage') or 0) * 100:.0f}%)")
        print(body)
        return 0

    out = args.out or f"/workspace/preopen-feed/{date_str}-{cp}.jsonl"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    # ATOMIC, never append. A slot's tape holds ONE snapshot. Appending meant that two
    # agents running the same slot against the same shared /workspace produced a tape
    # with one row per ticker PER RUN -- 100 rows for 53 tickers, measured 2026-11-09
    # 08:30 ET -- which breaks the fleet's "one row per ticker" rule and makes cron #17
    # read a stale record as the latest one.
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(body)
    os.replace(tmp, out)
    # The three numbers here are DIFFERENT things and must not be written as an
    # equation: `gainers`/`losers` are how many names each half of the scan
    # returned, and `mover_count` is how many distinct names they added up to.
    # Printed as "movers=20 = 20 up / 10 down" it reads as an arithmetic claim that
    # is simply false.
    print(f"preopen capture: wrote {len(res['rows'])} records to {out} "
          f"(pre-market band: {res.get('band_up')} up + {res.get('band_down')} down, "
          f"{res.get('band_total')} names, "
          f"quote-floor drops={len(res.get('thin_dropped') or [])}, "
          f"movers scan: {res.get('gainers')} up + {res.get('losers')} down, "
          f"{res['mover_count']} names, "
          f"trending={res['trending_count']}, "
          f"premarket_priced={res.get('premarket_priced')}, "
          f"premarket_unprinted={res.get('premarket_unprinted')}, "
          # THE ANCHOR, printed: the share of priced rows whose move agrees with the
          # scanner's own close. A healthy run is ~100%, and that number is what turns
          # "the tape's moves" into "the tape's moves, verified against the scanner".
          f"anchor={res.get('anchor_matched')}/{res.get('anchor_checked')}, "
          f"anchor_mode={res.get('anchor_mode')}, "
          f"roll={res.get('roll_live')}/{res.get('roll_checked')}, "
          f"as_of={res.get('as_of')}, stale_dropped={len(res.get('stale_dropped') or [])}, "
          f"catalysts: dated={res.get('catalyst_dated')} "
          f"(article={res.get('catalyst_article')}, edgar={res.get('catalyst_edgar')}, "
          f"router={res.get('catalyst_router')}), "
          f"pool={res.get('catalyst_pool')}, article_errors={res.get('article_errors')}, "
          # THE SEGMENT-AWARE PIPELINE'S OWN LEDGER (2026-11-30). The reply must be
          # able to say HOW the run spent, and a failure's REASON must survive the run.
          f"segment_small={res.get('pipeline_small')}, "
          f"edgar_first={res.get('pipeline_edgar_first')}, "
          f"article_asked={res.get('pipeline_article_asked')}"
          f"/{res.get('pipeline_article_candidates')} "
          f"(budget={res.get('pipeline_article_budget')}"
          f"{', SKIPPED: ' + res.get('pipeline_article_skipped') if res.get('pipeline_article_skipped') else ''}), "
          f"provider_budget={res.get('provider_remaining')}/{res.get('provider_limit')}"
          f"{' resets ' + str(res.get('provider_reset')) if res.get('provider_reset') else ''}, "
          f"rate_limited={res.get('article_rate_limited')}, "
          f"router_errors={res.get('router_errors')}, "
          f"sign_conflicts={res.get('sign_conflicts')}, "
          f"empty_dropped={len(res.get('empty_dropped') or [])}, "
          f"provider_errors={len(res.get('provider_errors') or [])}, "
          # THE MOVER COVERAGE LINE - the GATED number. The reply carries these
          # numbers, so they are MEASURED here and printed - the agent never
          # recomputes them by eye.
          f"mover_coverage={mv_str}, floor {mv_floor:.0f}%, "
          f"mover_coverage_degraded={'yes' if res.get('mover_coverage_below_floor') else 'no'}, "
          # THE WHOLE-TAPE COVERAGE - CONTEXT ONLY, never the gate.
          f"catalyst_coverage={res.get('catalyst_named')}/{len(res['rows'])} "
          f"({float(res.get('catalyst_coverage') or 0) * 100:.0f}%, "
          f"unexplained={res.get('catalyst_unexplained')} "
          f"[price-only={res.get('catalyst_price_only')}, "
          f"narrative-only={res.get('catalyst_narrative_only')}]), "
          f"errors={len(res.get('errors') or [])})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
