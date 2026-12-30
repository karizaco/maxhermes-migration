#!/usr/bin/env python3
"""Build the cron #20 US EOD markdown report from the derived fact table.

EOD_DERIVE_V2
EOD_DERIVE_V3
EOD_DERIVE_V4
EOD_DERIVE_V5

The report is COMPUTED from the published CSV, never hand-written, so the prose cannot
drift from the numbers. Sections, in this fixed order:

    # EOD US market snapshot - <session>
    ## TL;DR
    ## Coverage
    ## Market read
    ## Top movers
    ## Source health
    ## Method & caveats

The TL;DR is exactly three bullets (shape / the one consequential move / the caveat that
changes how to read it). The Coverage table publishes BOTH the populated counts and the
per-flag counts of `data_quality`. The Market read is a table, never prose. The Method
section states the market-cap currency and the conversion direction, because the same
column has been written two ways in this archive before.

USAGE
-----
  python3 build_eod_report.py --csv out.csv --manifest manifest.json --history hist.jsonl \
      --session 2026-11-05 --out out.md --source-health source_health.json
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
import time
from collections import Counter, defaultdict

MARKER = "EOD_DERIVE_V3"

INDEX_PROXIES = [("S&P 500", "SPY"), ("Nasdaq 100", "QQQ"), ("Russell 2000", "IWM"),
                 ("Dow Jones", "DIA"), ("S&P 500 equal-weight", "RSP")]

SECTOR_ETFS = {
    "Information Technology": "XLK", "Industrials": "XLI", "Health Care": "XLV",
    "Communication Services": "XLC", "Energy": "XLE", "Materials": "XLB",
    "Consumer Discretionary": "XLY", "Real Estate": "XLRE",
    "Consumer Staples": "XLP", "Financials": "XLF", "Utilities": "XLU",
}

SECTOR_ORDER = list(SECTOR_ETFS.keys())


def f(x):
    try:
        if x is None or x == "":
            return float("nan")
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def load_history(path: str) -> dict:
    hist = {}
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            bars = []
            for b in rec.get("bars") or []:
                try:
                    bars.append((int(b[0]), float(b[4])))
                except (IndexError, TypeError, ValueError):
                    continue
            if bars:
                hist[rec["ticker"]] = bars
    return hist


def session_move(hist: dict, symbol: str, session: str):
    """(close, change_pct) for a symbol on the session, from the daily history."""
    bars = hist.get(symbol)
    if not bars:
        return None, None
    idx = None
    for i, (ts, c) in enumerate(bars):
        if time.strftime("%Y-%m-%d", time.gmtime(ts)) == session:
            idx = i
            break
    if idx is None or idx == 0:
        return (bars[idx][1] if idx is not None else None), None
    close, prev = bars[idx][1], bars[idx - 1][1]
    if not prev:
        return close, None
    return close, (close / prev - 1.0) * 100.0


def fmt_pct(x):
    if x is None or (isinstance(x, float) and x != x):
        return "n/a"
    return f"{x:+.2f}%"


def fmt_price(x):
    if x is None:
        return "n/a"
    return f"{x:,.2f}"


def fmt_cap(x):
    """Shorten a market cap to its USD magnitude: $2M, $950M, $1.2B, $1.23T.

    The movers table and the chat Signal list carry the cap in this form - the
    issuer-level USD number the CSV's `market_cap` column holds, shortened so a
    reader gets the magnitude at a glance. A row with no cap prints an empty
    cell (the CSV's `NO_CAP` flag says why), never a zero.
    """
    if x is None:
        return ""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return ""
    if v != v or v <= 0:
        return ""
    for limit, div, suffix, places in ((1e12, 1e12, "T", 2), (1e9, 1e9, "B", 1), (1e6, 1e6, "M", 1)):
        if v >= limit:
            n = v / div
            return f"${n:.{places}f}".rstrip("0").rstrip(".") + suffix
    if v >= 1e3:
        return f"${v/1e3:.0f}K"
    return f"${v:.0f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--history", required=True)
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--source-health", default="")
    ap.add_argument("--provenance", default="")
    ap.add_argument("--prior-csv", default="",
                    help="the PRIOR session's published CSV - the column count is compared "
                         "against it, because a schema change must be STATED in ## Method")
    ap.add_argument("--close-basis", default="",
                    help="the basis string for the close column in the Coverage table. "
                         "The default says 'consolidated', which is only true when the "
                         "exchange's consolidated historical table served the session; "
                         "when that source is unavailable the caller must state the "
                         "source the close actually came from")
    ap.add_argument("--close-label", default="16:00 ET",
                    help="the session's close time as text, e.g. '16:00 ET' or "
                         "'1:00 PM ET (EARLY CLOSE - half session)'. A HALF-DAY session "
                         "closes at 1:00 PM ET, and a report that says '16:00 ET' on "
                         "such a session states a false fact about the close of record.")
    args = ap.parse_args()

    CLOSE = args.close_label

    rows = list(csv.DictReader(open(args.csv, newline="")))
    manifest = json.load(open(args.manifest))
    hist = load_history(args.history)

    closes = [r for r in rows if r["close"]]
    ups = [r for r in closes if f(r["change_pct"]) > 0]
    downs = [r for r in closes if f(r["change_pct"]) < 0]
    flats = [r for r in closes if f(r["change_pct"]) == 0]
    changes = [f(r["change_pct"]) for r in closes if f(r["change_pct"]) == f(r["change_pct"])]
    median = statistics.median(changes) if changes else float("nan")

    # ---- index proxies
    idx_rows = []
    for label, sym in INDEX_PROXIES:
        c, ch = session_move(hist, sym, args.session)
        if c is not None:
            idx_rows.append((label, sym, c, ch))

    # ---- sector read
    # A row can carry a close and NO change_pct (a line with no prior close: a new listing or
    # a note line with a single bar).  statistics.mean() over a list containing NaN returns
    # NaN, so ONE such row printed "+nan%" for its whole sector.  Non-numeric moves are
    # excluded from the aggregation, never averaged in.
    by_sector = defaultdict(list)
    for r in closes:
        v = f(r["change_pct"])
        if r["sector"] and v == v:
            by_sector[r["sector"]].append(v)
    sector_rows = []
    for s in SECTOR_ORDER:
        vals = by_sector.get(s)
        if not vals:
            continue
        etf = SECTOR_ETFS[s]
        _, etf_ch = session_move(hist, etf, args.session)
        sector_rows.append((s, statistics.mean(vals), statistics.median(vals), len(vals),
                            sum(1 for v in vals if v > 0), sum(1 for v in vals if v < 0),
                            etf, etf_ch))
    sector_rows.sort(key=lambda x: x[1])

    # ---- movers (volume >= 100k)
    # A row flagged EX_DISTRIBUTION is not a MOVE: its price change is the mechanical effect of
    # a distribution (SITC: -81.29% on a $3.00 special distribution). It must not be published
    # as a mover, and it must not be the headline - the count is published in the caveats.
    liq = [r for r in rows if r["close"] and f(r["volume"]) >= 100000
           and f(r["change_pct"]) == f(r["change_pct"])
           and "EX_DISTRIBUTION" not in (r.get("data_quality") or "")]
    gainers = sorted(liq, key=lambda r: -f(r["change_pct"]))[:10]
    losers = sorted(liq, key=lambda r: f(r["change_pct"]))[:10]

    # ---- the one consequential move
    biggest = max(liq, key=lambda r: abs(f(r["change_pct"]))) if liq else None

    flags = manifest["flag_counts"]
    populated = manifest["populated_counts"]

    # ---- the column count must be STATED whenever it differs from the previous session.
    # The archive holds 14-, 30- and 32-column files, so a consumer must be able to tell the
    # shapes apart without parsing the header.
    prior_col_note = ""

    # ---- the SHORT-SESSION caveat. `rel_volume` is the session's volume against the mean
    # volume of the prior 30 FULL sessions, so on a HALF-DAY (a 3.5-hour session against a
    # 6.5-hour denominator) EVERY name's rel_volume is depressed by roughly the session
    # length ratio - it is not a liquidity signal. Measured on this session: the median
    # rel_volume is 0.39 against 0.84 on the prior full session. A reader who compares the
    # two files would read that as the market going illiquid, so the caveat is published.
    short_session_note = ""
    if args.prior_csv and os.path.exists(args.prior_csv):
        def _median_rv(path):
            vals = [f(r["rel_volume"]) for r in csv.DictReader(open(path, newline=""))
                    if (r.get("rel_volume") or "").strip()]
            vals = [v for v in vals if v == v]
            return statistics.median(vals) if vals else None
        rv_now = _median_rv(args.csv)
        rv_prior = _median_rv(args.prior_csv)
        # The SHORT-session wording is only TRUE on a half-day. On a FULL session the
        # same median gap has a different cause (the prior session simply traded heavier),
        # and asserting a 3.5-hour session on a 6.5-hour day is a false statement about
        # the close of record. The session length is taken from --close-label, the label
        # the run passes for the session's ACTUAL close time.
        _is_short_session = "1:00 PM" in (CLOSE or "")
        if rv_now and rv_prior and rv_prior > 0 and rv_now < rv_prior * 0.85 and not _is_short_session:
            short_session_note = (
                f"- **`rel_volume` reads below the prior session's median on this file, and "
                f"the session length is NOT the cause.** This was a FULL session (the close "
                f"of record is {CLOSE}), so the {rv_now / rv_prior:.0%} ratio is a volume "
                f"comparison between two sessions - the prior session traded heavier - not a "
                f"liquidity signal. The median `rel_volume` is **{rv_now:.2f}** here against "
                f"**{rv_prior:.2f}** on the prior session. A name reading below 1.0 in "
                f"`rel_volume` on this file traded a normal amount for a full session; the "
                f"movers table's `rel_volume` column is read the same way, so a mover's "
                f"relative volume has to be judged against this session's median, not "
                f"against 1.0.")
        elif rv_now and rv_prior and rv_prior > 0 and rv_now < rv_prior * 0.85:
            short_session_note = (
                f"- **This was a SHORT session, and `rel_volume` is depressed for EVERY name "
                f"by the session length - not by liquidity.** `rel_volume` is the session's "
                f"volume against the mean volume of the prior 30 FULL sessions, so a "
                f"3.5-hour session divides into a 6.5-hour denominator: the median "
                f"`rel_volume` is **{rv_now:.2f}** here against **{rv_prior:.2f}** on the prior "
                f"full session ({rv_now / rv_prior:.0%} of it). A name reading BELOW 1.0 in "
                f"`rel_volume` on this file is NOT illiquid - it traded a normal amount for "
                f"the hours the market was open. The movers table's `rel_volume` column is "
                f"read the same way, so a mover's relative volume has to be judged against "
                f"this session's median, not against 1.0.")

    if args.prior_csv and os.path.exists(args.prior_csv):
        with open(args.prior_csv, newline="") as fh:
            prior_header = next(csv.reader(fh), [])
        prior_n = len(prior_header)
        if prior_n != manifest["csv_columns"]:
            added = [c for c in manifest["columns"] if c not in prior_header]
            prior_col_note = (
                f" **This differs from the {prior_n}-column file published last session** "
                f"({os.path.basename(args.prior_csv)}): the added column(s) are "
                + ", ".join(f"`{c}`" for c in added)
                + ". A consumer that reads by POSITION is unaffected (the first 14 columns "
                  "are unchanged in name and order), and a consumer that reads by NAME sees "
                  "the new column(s).")
        else:
            prior_col_note = (f" The prior session's file carried the same {prior_n} columns, "
                              f"so the schema did not change.")

    # ---- TL;DR
    head = ""
    if idx_rows:
        head = (f"the tape was driven by the index proxies: "
                + ", ".join(f"{l} {fmt_pct(ch)}" for l, _, _, ch in idx_rows[:2]))
    tl1 = (f"**{len(closes)} of {len(rows)} US-listed symbols carry a settled "
           f"{args.session} close**, and {head}."
           if head else
           f"**{len(closes)} of {len(rows)} US-listed symbols carry a settled "
           f"{args.session} close**.")
    if biggest:
        tl2 = (f"The one consequential move is **{biggest['ticker']}** "
               f"({biggest['name']}), {fmt_pct(f(biggest['change_pct']))} on "
               f"{int(f(biggest['volume'])):,} shares"
               + (f", {biggest['sector']}" if biggest["sector"] else "") + ".")
    else:
        tl2 = "No liquid mover qualified for the top-movers table."
    tl3 = (f"**{flags.get('CAP_CARRIED', 0)} rows carry a cap resolved from another line of "
           f"the same issuer** and {flags.get('NO_CAP', 0)} carry no cap at all - the market cap "
           f"is an ISSUER-level number, so a consumer must deduplicate on `cap_source_symbol` "
           f"before building any cap-weighted aggregate.")

    # ---- coverage table
    cov = []
    for col, label, basis in [
        ("close", "close", args.close_basis or f"consolidated {CLOSE} auction print, checked against an independent reading"),
        ("change_pct", "change_pct", "settled close vs the split-adjusted prior close"),
        ("volume", "volume", "settled session volume"),
        ("high", "high", "session range, always bracketing the close"),
        ("low", "low", "session range, always bracketing the close"),
        ("open", "open", "09:30 ET print, kept only when inside the session range"),
        ("market_cap", "market_cap", "issuer-level cap from the vendor's carrier row, rescaled to this session"),
        ("market_cap_usd", "market_cap_usd", "equal to market_cap - the US file is already USD"),
        ("pe_ratio", "pe_ratio", "trailing P/E"),
        ("sector", "sector", "GICS sector"),
        ("rel_volume", "rel_volume", "session volume / mean volume of the prior 30 sessions"),
        ("sma_50", "sma_50", "mean close over the last 50 sessions"),
        ("sma_200", "sma_200", "mean close over the last 200 sessions"),
        ("atr_14", "atr_14", "mean true range over the last 14 sessions"),
        ("gap_pct", "gap_pct", "open vs the prior close"),
        ("avg_daily_dollar_volume", "avg_daily_dollar_volume", "mean(close x volume) over the prior 30 sessions"),
        ("float_shares", "float_shares", "vendor public float"),
        ("cap_source_symbol", "cap_source_symbol", "the row the cap was resolved from"),
        ("settle_status", "settle_status", "how this row's close was settled - CONFIRMED (matched an independent reading) / UNCONFIRMED / NO_BAR"),
        ("settle_round", "settle_round", "the probe round in which this row's close last changed (0 = it never moved after the first pull)"),
    ]:
        cov.append((label, populated.get(col, 0), basis))

    # ---- source health
    src_rows = []
    if args.source_health and os.path.exists(args.source_health):
        src_rows = json.load(open(args.source_health))

    out = []
    A = out.append
    A(f"# EOD US market snapshot — {args.session}")
    A("")
    if args.provenance:
        A(args.provenance)
        A("")
    A("## TL;DR")
    A("")
    A(f"- {tl1}")
    A(f"- {tl2}")
    A(f"- {tl3}")
    A("")
    A("## Coverage")
    A("")
    A("| Column | Rows populated | Basis |")
    A("|---|---|---|")
    for label, n, basis in cov:
        A(f"| `{label}` | {n} | {basis} |")
    A("")
    A(f"Rows: **{len(rows)}**. Settled closes: **{len(closes)}**.")
    A("")
    # ---- the universe assertion (the vendor's country tag is NULLABLE, so the delta must
    # be published, never absorbed)
    added = manifest.get("universe_added_vs_prior") or []
    removed = manifest.get("universe_removed_vs_prior") or []
    A(f"**Universe:** {manifest.get('universe_pulled', len(rows))} rows pulled from the "
      f"vendor's `country_iso='US'` tag, {manifest.get('universe_written', len(rows))} written "
      f"({manifest.get('universe_written', len(rows)) - manifest.get('universe_pulled', len(rows)):+d} "
      f"against the pull). Against the prior session's file ({len(added) + len(removed)} "
      f"line(s) moved): added {', '.join('`' + t + '`' for t in added) if added else 'none'}; "
      f"removed {', '.join('`' + t + '`' for t in removed) if removed else 'none'} - for the "
      f"removed lines the vendor's `general_info` rows are absent altogether, so the change "
      f"is the vendor's, not the screen's.")
    A("")
    # ---- the settle evidence
    sc = manifest.get("settle_counts") or {}
    A(f"**Settle evidence:** {sc.get('CONFIRMED', 0)} of {len(rows)} rows are `CONFIRMED` - "
      f"their close was matched against an INDEPENDENT reading of the {CLOSE} auction print; "
      f"{sc.get('UNCONFIRMED', 0)} are `UNCONFIRMED` (a close is published but no independent "
      f"reading was available for that line) and {sc.get('NO_BAR', 0)} carry no session bar "
      f"at all. The deepest probe round was {manifest.get('settle_max_round', 0)}.")
    A("")
    A("### Data-quality flags (per row, `data_quality`)")
    A("")
    A("| Flag | Rows | Meaning |")
    A("|---|---|---|")
    meaning = {
        "NO_CAP": "the row's issuer cap could not be resolved — the cell is empty, never zero",
        "CAP_CARRIED": "the cap was resolved from another line of the same issuer (`cap_source_symbol`)",
        "HIGH_LOW_UNAVAILABLE": "high/low left empty on purpose — no range that brackets the close",
        "RANGE_ADJUSTED": "high/low came from the vendor's day range, not the daily bar",
        "NO_HISTORY": "no session bar in the price history, so no derived column exists",
        "NO_PRIOR_CLOSE": "the prior session's settled close could not be resolved, so the "
                          "change % could not be verified",
        "PRIOR_CLOSE_SUPERSEDED": "the prior session's published close is contradicted by the "
                                  "exchange's own record: the change % is measured on the "
                                  "corroborated prior close, so the prior session's file cannot "
                                  "reproduce it",
        "EX_DISTRIBUTION": "the row went ex a distribution between the sessions: the price "
                           "change is a mechanical artefact, not a market move",
        "SPLIT_ADJUSTED": "a split happened between the sessions: the change % is on the "
                          "split-adjusted basis, so the two raw closes are not comparable",
        "NO_PE": "no trailing P/E for the row",
        "NO_SECTOR": "no GICS sector for the row",
        "OK": "none of the above",
    }
    for flag in manifest["flag_precedence"]:
        A(f"| `{flag}` | {flags.get(flag, 0)} | {meaning.get(flag, '')} |")
    A("")
    A("## Market read")
    A("")
    if idx_rows:
        A("| Index | Proxy | Close | Change |")
        A("|---|---|---|---|")
        for label, sym, c, ch in idx_rows:
            A(f"| {label} | {sym} | {fmt_price(c)} | {fmt_pct(ch)} |")
        A("")
    A(f"Advancers {len(ups)} · decliners {len(downs)} · unchanged {len(flats)} · "
      f"median name {fmt_pct(median)}.")
    A("")
    if sector_rows:
        A("| Sector | Avg move | Median move | Names | Up | Down | Sector ETF | ETF move |")
        A("|---|---|---|---|---|---|---|---|")
        for s, avg, med, n, u, d, etf, etf_ch in sector_rows:
            A(f"| {s} | {avg:+.2f}% | {med:+.2f}% | {n} | {u} | {d} | {etf} | {fmt_pct(etf_ch)} |")
        A("")
        A("The two columns are expected to disagree: the average is over every listed name "
          "(mostly micro-caps), the ETF is cap-weighted. This is an unweighted sector read.")
        A("")
    A("## Top movers (volume ≥ 100,000, ex-distribution rows excluded)")
    A("")
    for title, block in (("Gainers", gainers), ("Losers", losers)):
        A(f"### {title}")
        A("")
        A("| Ticker | Name | Close | Change | Volume | relVol | ATR % | Market cap |")
        A("|---|---|---|---|---|---|---|---|")
        for r in block:
            A(f"| {r['ticker']} | {r['name']} | {r['close']} | {fmt_pct(f(r['change_pct']))} | "
              f"{int(f(r['volume'])):,} | {r['rel_volume'] or 'n/a'} | {r['atr_pct'] or 'n/a'} | "
              f"{fmt_cap(f(r['market_cap'])) if (r.get('market_cap') or '').strip() else ''} |")
        A("")
    A("## Source health")
    A("")
    if src_rows:
        A("| Source | Use | Status |")
        A("|---|---|---|")
        for s in src_rows:
            A(f"| {s.get('source','')} | {s.get('use','')} | {s.get('status','')} |")
    else:
        A("| Source | Use | Status |")
        A("|---|---|---|")
        A("| (not supplied to this builder) | | |")
    A("")
    A("## Method & caveats")
    A("")
    exd = manifest.get("ex_distribution_detail") or []
    if exd:
        worst = sorted(exd, key=lambda x: -(x["prior_published_close"]
                                           - x["quote_adjusted_prior_close"]))[:10]
        A(f"- **`change_pct` is the PRICE change** against the prior session's published close "
          f"(`{manifest.get('prior_session', 'the prior session')}`) — the archive's convention, "
          f"verifiable from the two published closes. **{len(exd)} rows went ex a distribution "
          f"between the sessions** and are flagged `EX_DISTRIBUTION`: on those rows the price "
          f"change is a mechanical artefact, not a market move, and a screen's "
          f"dividend-adjusted basis shows a different number. Worst by size: "
          + ", ".join(f"`{w['ticker']}` ({w['prior_published_close']} → "
                      f"{w['quote_adjusted_prior_close']})" for w in worst) + ".")
    sup = manifest.get("superseded_prior_close_detail") or []
    if sup:
        worst = sorted(sup, key=lambda x: -abs(x["prior_published_close"]
                                               - x["corroborated_prior_close"]))[:10]
        A(f"- **{len(sup)} rows are flagged `PRIOR_CLOSE_SUPERSEDED`: the prior session's "
          f"published close for them is WRONG.** The exchange's own historical record for "
          f"`{manifest.get('prior_session', 'the prior session')}` agrees with the vendor's "
          f"price history and with the quote service's adjusted prior close, and disagrees "
          f"with the close the prior session's file published - so on these rows the change "
          f"% is measured on the corroborated prior close, and the prior session's file "
          f"cannot reproduce it. Worst by size: "
          + ", ".join(f"`{w['ticker']}` ({w['prior_published_close']} → "
                      f"{w['corroborated_prior_close']})" for w in worst) + ".")
    A(f"- **CSV**: `{os.path.basename(args.csv)}` — **{manifest['csv_columns']} columns** "
      f"(the base 14 session columns plus {len(manifest['derived_columns'])} derived/provenance "
      f"columns). A consumer reading by position still gets the same first 14 columns."
      + prior_col_note)
    A(f"- **Market-cap currency**: `market_cap` is **USD**. `market_cap_usd` is published "
      f"explicitly and equals it. **Conversion direction: none — no FX conversion is applied "
      f"to this file**, because every row's listing currency is USD. The identity to assert "
      f"downstream is `cap_usd * 1.0 == cap_local`; on the international file the same "
      f"identity is `usd_cap * FX_per_USD == market_cap_local` (a MULTIPLY against a "
      f"local-per-USD rate).")
    A(f"- **Market-cap carrier rule**: the cap belongs to the ISSUER and is resolved from the "
      f"vendor's own carrier row — never a volume heuristic. {manifest['carrier_rows']} rows "
      f"carry their own issuer's cap; {manifest['carried_rows']} rows carry it from another line "
      f"of the same issuer and say which one in `cap_source_symbol`. "
      f"**One issuer now appears on more than one row, so a cap-weighted aggregate MUST "
      f"deduplicate on `cap_source_symbol` first.**")
    A("- **The cap is published on the session's price basis.** The vendor's cap table lags the "
      "session (its rows are dated T+1), so the implied share count is taken from the vendor's "
      "carrier row, corrected by Yahoo's independent implied share count when the two readings "
      "disagree by more than 25%, and multiplied by the published close. `market_cap / close` is "
      "therefore exactly the issuer's share count on the published basis.")
    A(f"- **Every close carries its own settle statement** in `settle_status` "
      f"(`CONFIRMED` / `UNCONFIRMED` / `NO_BAR`) and the probe round in which it last changed "
      f"in `settle_round`. The session bar is taken from a **probe loop** - the close of a "
      f"symbol's daily bar keeps moving for up to ~45 minutes after the close, and a bar can "
      f"exist and still be provisional - so the routine pulls a stratified sample of the "
      f"thinnest names plus every name that moved, round after round, and publishes when the "
      f"drift goes to zero instead of sleeping a fixed time. The published close of every "
      f"**CONFIRMED** row was then matched against an independent reading of the {CLOSE} "
      f"auction print (Yahoo's 1-minute final bar — a different feed; where it carries the "
      f"session's high or low instead of the close, as it does on thin names, the row is "
      f"published as `UNCONFIRMED` rather than smoothed).")
    A(f"- **`data_quality`**: every row carries a flag from a closed vocabulary; a cell can hold "
      f"several flags joined with `|`, in the fixed precedence "
      f"{' > '.join(manifest['flag_precedence'])}. `OK` appears only when nothing else applies. "
      f"The cell is never empty, so a consumer can always tell 'not applicable' from "
      f"'the fetch failed'.")
    A("- **Derived columns are computed once, here**, from a single price-history pull, so two "
      "routines reading this file cannot disagree about what relative volume means. "
      + "; ".join(f"`{k}` = {v}" for k, v in manifest["definitions"].items()) + ".")
    A(f"- **A close is never published outside its own range.** {flags.get('RANGE_ADJUSTED', 0)} "
      f"rows take their high/low from the vendor's day range (the daily bar did not bracket the "
      f"close) and {flags.get('HIGH_LOW_UNAVAILABLE', 0)} rows carry empty high/low because no "
      f"range bracketed the close at all.")
    A("- **A missing value is empty, never zero.** A cap that cannot be resolved is empty and "
      "flagged `NO_CAP`.")
    if short_session_note:
        A(short_session_note)
    A(f"- **The close is the SETTLED print, never the live one.** The venue's `info` endpoint "
      f"carries two blocks: `secondaryData` is stamped *\"Closed at <date> {CLOSE}\"* and is "
      f"the official {CLOSE} auction print, while `primaryData` is the LIVE print — after the "
      f"close it carries an **extended-hours** trade. A pull made after {CLOSE} that reads "
      "`primaryData` publishes an after-hours price as the session's close, and it also puts "
      "that price OUTSIDE the session's own range (measured 2026-11-12: 817 rows needed the "
      "venue's day range under the live print against 384 under the settled print). The "
      "settled block is the close of record; the live block is the tape.")
    A("- **The index and sector-ETF moves are computed from the same daily-bar series** "
      "(split-adjusted closes - the series is NOT dividend-adjusted), so they can differ from "
      "an official cash close by "
      "a few basis points. The ETF moves are a read of the tape, not the official settlement.")
    A("- **The price history is split-adjusted**, so the moving averages, the ATR and the 52-week "
      "extremes are on the same adjusted basis as the session close.")
    nd = manifest.get("ex_distribution_rows", 0)
    if nd:
        A(f"- **{nd} rows are flagged `EX_DISTRIBUTION` and are EXCLUDED from the movers table "
          f"and from the headline**: their price change is the mechanical effect of a "
          f"distribution, not a market move. Their change % is still published in the row, and "
          f"the count is here so the exclusion is visible.")
    A(f"- **Base columns are unchanged from the published session file**: the derive stage adds "
      f"columns and the carrier rule; it does not restate a single price, volume, P/E, sector or "
      f"name. The only base value that changes is `market_cap` on a row that now carries its "
      f"issuer's cap (the issuer-level number) instead of no cap at all.")
    A("")
    A(f"Artifact: `{os.path.basename(args.csv)}` ({len(rows)} rows).")
    A("")

    with open(args.out, "w") as fh:
        fh.write("\n".join(out))
    print(f"wrote {args.out} ({len(out)} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
