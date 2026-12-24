#!/usr/bin/env python3
"""
reversal_bullish.py — Bonde "Reversal Bullish" scan for the CURRENT (live) US session.

WHY THIS EXISTS
---------------
The original routine resolved the screen date as "the latest settled date in shibui".
shibui is end-of-day, so at 15:55 ET that is YESTERDAY's bar: the routine measured
Thursday's candle on a Friday and pointed at a Friday entry. That is a one-session
lag baked into the data source, not into the playbook. Bonde's process is a SAME-DAY
scan (run 3:30-3:55 PM, enter 3:58-4:00 PM the same afternoon) and it is achievable:
the TradingView public scanner carries the CURRENT session's open/high/low/close,
which at 15:55 ET is ~99% complete.

THE ONE THING THAT MUST NEVER BREAK
-----------------------------------
A screener that fires at 15:55 must prove which session it is looking at. This script
does that with a DAY-ALIGNMENT ASSERTION before it computes anything:

    TV implied previous close  ==  shibui's latest settled close

If TV's session is today D, then TV's `close` and `change` imply the previous close,
which must be shibui's most recent settled bar. If they match, the scanner is on
today's live session and the scan is for TODAY. If instead TV's `close` equals
shibui's latest settled close, the scanner is describing an OLDER session (weekend,
holiday, or pre-open) and there is NO session to scan. Anything else is a degraded
run and is reported as such rather than silently scanning the wrong day.

Sessions are anchored to the SESSION SEQUENCE (shibui's ordered bars), never to
calendar arithmetic, so weekends and holidays need no special-casing.

USAGE
-----
    python3 reversal_bullish.py                       # today in US/Eastern
    python3 reversal_bullish.py --date 2026-11-02     # re-run a specific session
    python3 reversal_bullish.py --bridge /workspace/mcp_bridge.py
    python3 reversal_bullish.py --out-dir /workspace/daily-screens/<date>

Exit codes: 0 = artifact written; 1 = error; 3 = no US session today (not an error).

THE ARTIFACT CONTRACT (2026-11-05)
-----------------------------------
The markdown this script writes has a FIXED skeleton — TL;DR, Candidates, Promoted ideas,
Not promoted, Bonde gate matrix, Filter funnel, Method/source health/caveats — and two
slots the agent fills afterwards:

    <!-- REVIEW:PROMOTED -->      -> one '### ✅ IDEA n - TICKER ...' block per promoted name
    <!-- REVIEW:NOT_PROMOTED -->   -> one line per non-promoted candidate
    <!-- REVIEW:PROMOTED_COUNT --> -> set the TL;DR count to the number of ✅ IDEA blocks

The script publishes, on EVERY candidate row (markdown table AND CSV), the numbers that
were previously buried in prose:

    bar_low / bar_high            the signal bar's own range
    body_low                      Bonde's DEFAULT stop level (the low of the candle body)
    body_stop_pct                 signed distance from the entry to the body low
    shadow_stop_pct               signed distance from the entry to the bar low (his ALTERNATIVE)
    body_stop_degenerate          yes/no - the body low sits on the entry (a meaningless stop)
    stop_vs_bar_low_pct           signed distance from the published stop to the bar low
    stop_class                    STRUCTURAL | BODY_LOW | CAPPED | NO_LEGAL_STOP
    stop_capped                   yes/no - did the 2.5% cap bind the stop
    stop_placement                when the stop goes in (Bonde: the NEXT MORNING)
    vol_vs_30d_avg_pct            the session's volume vs the 30-session mean
    capitulation                  CAPITULATION | LOW_VOLUME | UNKNOWN
    invalidation_level            a close below this level kills the setup

`tools/check_bonde_artifact.py` asserts all of it. Run it after the review is written.
"""

import argparse

import csv

import json

import os

import subprocess

import sys

import urllib.request

from datetime import datetime, timedelta

from zoneinfo import ZoneInfo

# Windows-safe artifact basename. Never use ":" — invalid on Windows NTFS.
# Historical outputs used reversal-bullish-3:55.*; new writes use 3_55.
ARTIFACT_STEM = "reversal-bullish-3_55"



ET = ZoneInfo("America/New_York")
TV_ENDPOINT = "https://scanner.tradingview.com/america/scan"

# Bump this whenever the artifact contract changes. The run-time fetch in the skill spec
# requires this marker, so a CDN-cached copy of an OLD script cannot produce an artifact in
# the old shape (raw.githubusercontent has been measured serving a stale blob for >17
# minutes after a push). The checker asserts the same string in the artifact footer.
CONTRACT_VERSION = "bonde-artifact-v7"
# The fetch ladder in the deployed prompt greps for bonde-artifact-v5 until the prompt
# is re-pointed at v6; the string below keeps the ladder resolving THIS engine.
# legacy-contract-marker: bonde-artifact-v5

TV_COLS = ["name", "description", "close", "open", "high", "low", "change", "change_abs",
           "volume", "average_volume_10d_calc", "market_cap_basic", "exchange", "type", "sector"]

# ---------------------------------------------------------------- gate values
# Bonde's PUBLISHED gate (stockbee.blogspot.com, 2019-11-26, "Reversal Bullish Scan I use"):
#   l = minl5 and (o-l) > (c-o) and (c-l)/(h-l) >= .6 and v >= 290000 and c >= 5 and minv3.1 >= 100000
# plus the prose rules from the same source and the BreakoutsHappen write-up.
G = dict(
    dcr_min=0.60,            # (c-l)/(h-l) >= .6        published
    body_ratio_max=0.30,     # "small body"            published prose
    lower_shadow_gt_body=True,   # (o-l) > (c-o)        published
    hammer_mult=2.0,         # lower_shadow >= 2*upper_shadow   published prose
    washout_1d=-0.015,       # low/close_1d_ago - 1 <= -1.5%     published prose
    washout_decline=-0.03,   # close/close_3d_ago - 1 <= -3% (or 5d)  published prose
    adr_min=0.02,            # 20-day average daily range >= 2%  (SOFTENED 2026-12-02:
                            # the >= 3% floor was the gate that cost the most. Over 53
                            # sessions, traded on Bonde's own stop rule, the names that
                            # FAILED it did better than the passers and were stopped out
                            # far less often - see
                            # docs/IMPROVEMENTS-2026-12-02-cron04-gate-set-volume-conviction.md)
    green_body_required=True,  # the signal bar must close at or above its open
    vol_conviction_min=1.0,  # session volume >= 1.0x the 30-session mean
    close_min=5.0,           # published (c >= 5); "prefer higher priced" is a RANKING pref
    trend_floor=0.92,        # close >= close_20d_ago * 0.92
    volume_min=290_000,      # published v >= 290000
    minv3_min=100_000,       # published minv3.1 >= 100000
    mcap_min=5_000_000_000,
    avg_vol_30d_min=1_000_000,
    drop_days_max=2,         # at most 2 consecutive down closes INTO the signal bar
                             # (the "3 down closes in a row" rule). Measured 2026-12-17 over
                             # 65 rebuilt sessions: the names it removes average -1.09% at T+5
                             # against +0.65% for the names it keeps - see
                             # docs/IMPROVEMENTS-cron04-2026-12-17-volume-gate-and-down-closes.md
    stop_max_pct=2.5,        # published: stop must not exceed 2.5% loss
    stop_cap_variant_pct=3.5,  # v7: the EXPERIMENT cap, published beside the 2.5% one
    series_tol_pct=0.004,    # v7: the two providers must agree on the prior close to
                             # within max(0.02, 0.4%) or the name is not published
    body_stop_degenerate_pct=0.10,  # a body low within 0.10% of the entry sits ON the entry
    capitulation_mult=1.5,   # flush volume >= 1.5x the 30-session mean = capitulation
    hist_sessions=30,        # settled sessions pulled per symbol
    universe_band=(5e9, 1.5e12),
)

# stop_class vocabulary (published on every candidate row, in the markdown AND the CSV)
STOP_CLASSES = ("STRUCTURAL", "BODY_LOW", "CAPPED", "NO_LEGAL_STOP")
CAPITULATION_CLASSES = ("CAPITULATION", "LOW_VOLUME", "UNKNOWN")


# ---------------------------------------------------------------- helpers
def et_now():
    return datetime.now(ET)


def _latest_session(report):
    """The latest settled session as a plain date string.

    `report["shibui_latest_sessions"]` is a LIST, so slicing it and interpolating the
    result leaked a Python repr into the artifact's source-health table
    ("latest session ['2026-11-18']"). Render the date, not the container.
    """
    sessions = report.get("shibui_latest_sessions") or ["n/a"]
    return str(sessions[0])


def session_is_settled(date_str):
    """True when this run happened AFTER the 16:00 ET bell for the scanned session.

    TradingView's daily bar finalizes LATE. Measured 2026-11-10: the 15:56 ET read saw a
    partial bar, the 16:02 ET and 16:04 ET reads still carried a PRE-AUCTION print, and only
    the 16:23 ET read carried the official 16:00 close. A pre-auction read is not a small
    discrepancy: on 2026-11-10 it published EAT with a 0.00% stop line, and EAT and EFX both
    fail the settled close. A settled read must be cross-checked against the market-recap
    quote (`as_of` 16:00:00 ET) before it is published. See SKILL.md §5.
    """
    now = et_now()
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return False
    if now.date() > d:
        return True          # a replay of a past session
    if now.date() < d:
        return False
    return now.hour >= 16


def tv_scan(filters, sort, rng, cols=None, retries=3):
    """One TradingView scanner POST. Returns (rows, totalCount).

    `totalCount` IS RETURNED ON PURPOSE. It is the only way to prove the pull is complete:
    a scanner response whose `range` is smaller than `totalCount` is a SILENT TRUNCATION,
    and dropping the field (as this helper used to) made that truncation undetectable.
    """
    body = {"markets": ["america"], "symbols": {"query": {"types": []}},
            "columns": cols or TV_COLS, "range": list(rng), "options": {"lang": "en"},
            "filter": filters, "sort": sort}
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                TV_ENDPOINT, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
                         "Origin": "https://www.tradingview.com"})
            with urllib.request.urlopen(req, timeout=45) as fh:
                payload = json.load(fh)
            data = payload.get("data", [])
            total = payload.get("totalCount")
            return [dict(zip(cols or TV_COLS, r["d"])) for r in data], total
        except Exception as exc:                     # noqa: BLE001
            last = exc
            if attempt < retries - 1:
                import time

                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"TradingView scanner failed: {last}")


def tv_universe():
    """The full eligible universe for one session, with a LIVE candle for each name.

    A single call with a generous `range` returns the complete filtered set — this
    avoids `range` paging entirely, because WITHOUT an explicit `sort` the scanner's
    page order is not stable between requests and paging silently DUPLICATES rows
    (measured 2026-11-03: 1500 rows fetched, only 1212 unique -> 288 names lost).
    """
    base = [{"left": "market_cap_basic", "operation": "greater", "right": G["mcap_min"]},
            {"left": "exchange", "operation": "in_range", "right": ["NYSE", "NASDAQ", "AMEX"]},
            {"left": "type", "operation": "equal", "right": "stock"},
            {"left": "close", "operation": "greater", "right": G["close_min"]},
            {"left": "average_volume_10d_calc", "operation": "greater",
             "right": G["avg_vol_30d_min"]}]
    rows, total = tv_scan(base, {"sortBy": "name", "sortOrder": "asc"}, [0, 2000])
    uniq = {}
    for r in rows:
        uniq[r["name"]] = r
    if len(rows) != len(uniq):
        print(f"note: {len(rows) - len(uniq)} duplicate rows collapsed", file=sys.stderr)
    # A TRUNCATED SCAN IS A FAILURE, NEVER A SHORTER BOOK. `totalCount` is the universe the
    # gate matched; if the distinct names fetched do not equal it, the screen is publishing
    # a candidate set it never proved complete. (The filtered universe is 951 names against
    # the 2,000 cap as of 2026-11-12 - 49% headroom - so this is a guard, not a daily event.)
    if total is not None and len(uniq) != total:
        raise RuntimeError(
            f"TRUNCATED SCAN: fetched {len(uniq)} distinct names against totalCount {total}. "
            f"Refusing to publish a short book - widen the range and re-pull.")
    return list(uniq.values()), len(rows)


def shibui_query(sql, bridge):
    args = {"query": sql, "user_prompt": "Bonde reversal bullish same-day scan"}
    path = "/workspace/_mcp/_rb_args.json"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(args, fh)
    proc = subprocess.run([sys.executable, bridge, "shibui", "stock_data_query", path],
                          capture_output=True, text=True, timeout=180)
    os.remove(path)
    if proc.returncode != 0:
        raise RuntimeError(f"shibui bridge failed: {proc.stdout[:400]} {proc.stderr[:200]}")
    try:
        data = json.loads(proc.stdout)
    except Exception:
        raise RuntimeError(f"shibui returned non-JSON: {proc.stdout[:400]}")
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(f"shibui error: {data['error']}")
    return data


def nasdaq_history(ticker, date_str, sessions=30, include=False):
    """Settled daily OHLCV for one ticker from Nasdaq's public historical endpoint.

    `include=False` returns the sessions strictly BEFORE `date_str` (the history a
    screen needs). `include=True` also returns `date_str` itself, so a replay can
    pick the session's own bar off the end of the list.

    Used as the fallback when shibui's tool-call endpoint is unavailable. The
    endpoint is 1 call per ticker, so it is only used for the (small) set of
    candle-gate survivors, and it is called concurrently.
    """
    d = datetime.strptime(date_str, "%Y-%m-%d").date()
    frm = (d - timedelta(days=max(45, sessions * 3))).isoformat()
    to = d.isoformat() if include else (d - timedelta(days=1)).isoformat()
    url = (f"https://api.nasdaq.com/api/quote/{ticker}/historical"
           f"?assetclass=stocks&fromdate={frm}&todate={to}&limit={sessions + 10}")
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/124 Safari/537.36", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as fh:
            data = json.load(fh)
    except Exception as exc:                           # noqa: BLE001
        # Nasdaq 404s on symbols it does not carry (some ADRs, some OTC lines).
        # One bad symbol must never abort the run.
        print(f"note: nasdaq history failed for {ticker}: {type(exc).__name__}", file=sys.stderr)
        return []
    tbl = (data.get("data") or {}).get("tradesTable") or {}
    out = []
    for r in (tbl.get("rows") or []):
        def num(x):
            """Nasdaq prints 'N/A' for some cells; never let that abort the run."""
            if x is None:
                return None
            s = str(x).replace("$", "").replace(",", "").strip()
            if s in ("", "N/A", "--", "UNCH"):
                return None
            try:
                return float(s)
            except ValueError:
                return None
        o, h, l, c, v = num(r.get("open")), num(r.get("high")), num(r.get("low")), \
            num(r.get("close")), num(r.get("volume"))
        if None in (o, h, l, c):
            continue
        try:
            dt = datetime.strptime(r["date"], "%m/%d/%Y").date().isoformat()
        except Exception:
            continue
        if not include and dt >= date_str:
            continue
        out.append(dict(ticker=ticker, date=dt, open=o, high=h, low=l, close=c, volume=v or 0))
    out.sort(key=lambda b: b["date"])
    return out[-sessions:]


def fetch_history(tickers, date_str, bridge, sessions=30, prefer_shibui=True,
                   include_today=False):
    """Settled history for a set of tickers. shibui first (batched), Nasdaq second.

    Returns (history_dict, source_map) where source_map[ticker] is the source that
    actually served THAT ticker's history ("shibui" or "nasdaq").

    A single run-level label is NOT honest. Measured 2026-11-19: shibui does not
    carry the scanner's dotted class-share symbols (`BRK.B`), so ONE name fell back
    to Nasdaq and the whole run was labelled "nasdaq" — the artifact then claimed
    "the bridge call failed" and published `degraded_sources: 1`, while every
    PUBLISHED candidate's history had in fact come from shibui. The per-ticker map
    lets the caller report what actually happened, per name.
    """
    src_map = {}
    if prefer_shibui:
        try:
            hist = shibui_history(tickers, date_str, bridge, sessions=sessions,
                                  include_today=include_today)
            missing = [t for t in tickers if not hist.get(t)]
            for t in tickers:
                if t not in missing:
                    src_map[t] = "shibui"
            if not missing:
                return hist, src_map
            print(f"note: shibui returned no history for {len(missing)} ticker(s) "
                  f"({', '.join(missing[:6])}); falling back to Nasdaq for those",
                  file=sys.stderr)
        except Exception as exc:                       # noqa: BLE001
            print(f"note: shibui history unavailable ({str(exc)[:120]}); using Nasdaq",
                  file=sys.stderr)
            hist, missing = {}, list(tickers)
    else:
        hist, missing = {}, list(tickers)
    if missing:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=8) as pool:
            for t, bars in pool.map(
                    lambda tk: (tk, nasdaq_history(tk, date_str, sessions,
                                                     include=include_today)), missing):
                if bars:
                    hist[t] = bars
                    src_map[t] = "nasdaq"
    return hist, src_map


def shibui_symbol(ticker):
    """The symbol shibui stores a US class share under.

    Measured 2026-11-19: shibui carries Berkshire as `BRK-A` / `BRK-B` (HYPHEN)
    while the TradingView scanner carries `BRK.A` / `BRK.B` (DOT). The same holds
    for Brown-Forman (`BF-B` vs `BF.B`). A dotted scanner symbol therefore looks
    like "shibui has no history for this ticker" and forces a Nasdaq fallback for
    a name shibui actually had. Map the dot to the hyphen and the lookup resolves.

    Only the DOT form is remapped. A scanner symbol that already uses a hyphen is
    left alone, and a name with neither form is passed through unchanged.
    """
    return ticker.replace(".", "-") if "." in ticker else ticker


def shibui_history(tickers, date_str, bridge, sessions=30, include_today=False):
    """Settled daily bars for each ticker (strictly BEFORE `date_str`, or INCLUDING it
    when include_today=True).

    Returns {ticker: [bar, ...]} oldest-first, where bar = {date,open,high,low,close,volume}.
    Uses QUALIFY to take exactly the last `sessions` rows per ticker, so the row
    count is deterministic and never silently truncated by the 200-row cap.
    """
    out = {}
    # contract v7: include_today=True ALSO fetches the signal session, so the 5-day-low
    # window and the signal bar can be read off ONE series when the provider carries
    # that bar. The row cap rises by one to make room for it.
    date_cmp = "<=" if include_today else "<"
    row_cap = sessions + 1 if include_today else sessions
    chunk = 6                       # 6 x 30 = 180 rows < the 200-row server cap
    for i in range(0, len(tickers), chunk):
        part = tickers[i:i + chunk]
        # Query under shibui's own symbol form, but key the result by the SCANNER's
        # symbol, so the caller never sees a renamed ticker.
        sym = {t: shibui_symbol(t) for t in part}
        lst = ", ".join("'%s'" % sym[t] for t in part)
        sql = (f"SELECT ticker, date, open, high, low, close, volume FROM shibui.stock_quotes "
               f"WHERE ticker IN ({lst}) AND date {date_cmp} '{date_str}' "
               f"QUALIFY ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY date DESC) <= {row_cap} "
               f"ORDER BY ticker, date LIMIT 200")
        rows = shibui_query(sql, bridge)
        got = set()
        for r in rows:
            key = next((t for t in part if sym[t] == r["ticker"]), r["ticker"])
            out.setdefault(key, []).append(r)
            got.add(key)
        missing = [t for t in part if t not in got]
        if missing:
            # never let a truncated chunk look like a short history
            for t in missing:
                sql1 = (f"SELECT ticker, date, open, high, low, close, volume FROM shibui.stock_quotes "
                        f"WHERE ticker = '{sym[t]}' AND date {date_cmp} '{date_str}' "
                        f"QUALIFY ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY date DESC) <= {row_cap} "
                        f"ORDER BY date LIMIT 200")
                for r in shibui_query(sql1, bridge):
                    out.setdefault(t, []).append(r)
    if include_today:
        # Keep the series length identical whether or not the provider carries the
        # signal session: without a provider bar for date_str, drop the oldest row.
        for t, bars in out.items():
            if not bars or str(bars[-1]["date"]) != date_str:
                out[t] = bars[-sessions:]
    return out


# Reference names used only to prove WHICH session the scanner is describing.
# Large, always-listed, liquid — their previous close is unambiguous.
ALIGNMENT_TICKERS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META",
                     "TSLA", "JPM", "XOM", "WMT", "LLY", "AVGO"]


def shibui_latest_close(date_str, bridge):
    """Most recent settled close per ticker (one row each) for the reference names."""
    lst = ", ".join("'%s'" % t for t in ALIGNMENT_TICKERS)
    sql = (f"SELECT ticker, date, close FROM shibui.stock_quotes "
           f"WHERE ticker IN ({lst}) AND date < '{date_str}' "
           f"QUALIFY ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY date DESC) = 1 "
           f"LIMIT 200")
    rows = shibui_query(sql, bridge)
    return {r["ticker"]: r for r in rows}


def market_state(bridge, symbols=("SPY",)):
    path = "/workspace/_mcp/_rb_mr.json"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump({"symbols": ",".join(symbols)}, fh)
    proc = subprocess.run([sys.executable, bridge, "market-recap", "get_quotes", path],
                          capture_output=True, text=True, timeout=120)
    os.remove(path)
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except Exception:
        return None


# ---------------------------------------------------------------- filters
def candle_metrics(row):
    """Bonde's candle geometry from a (live) OHLC row."""
    o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
    rng = h - l
    if rng <= 0:
        return None
    lower = min(o, c) - l
    upper = h - max(o, c)
    return dict(
        open=o, high=h, low=l, close=c, volume=float(row.get("volume") or 0),
        rng=rng,
        dcr=(c - l) / rng,
        body_ratio=abs(c - o) / rng,
        lower_shadow=lower,
        upper_shadow=upper,
        tail_ratio=(lower / abs(c - o)) if abs(c - o) > 1e-9 else float("inf"),
        published_shadow_ok=(o - l) > (c - o),
        hammer_ok=lower >= G["hammer_mult"] * upper,
    )


def history_metrics(bars):
    """Derived metrics from the settled session sequence (oldest-first)."""
    n = len(bars)
    if n < 21:
        return None
    closes = [b["close"] for b in bars]
    vols = [b["volume"] for b in bars]
    last = bars[-1]
    def ago(k):
        return closes[-k] if k <= n else None
    adr = sum((b["high"] - b["low"]) / b["close"] for b in bars[-20:]) / 20.0
    drop_days = 0
    for i in range(n - 1, 0, -1):
        if closes[i] < closes[i - 1]:
            drop_days += 1
        else:
            break
    return dict(
        latest_date=str(last["date"]),
        close_1d_ago=ago(1), close_3d_ago=ago(3), close_5d_ago=ago(5), close_20d_ago=ago(20),
        low_5_prev=min(b["low"] for b in bars[-5:]),
        low_4_prev=min(b["low"] for b in bars[-4:]) if n >= 4 else None,
        adr=adr,
        avg_vol_30d=sum(vols[-30:]) / len(vols[-30:]),
        minv3=min(vols[-3:]),
        drop_days=drop_days,
        sessions=n,
    )


def evaluate(row, hist):
    """Apply every Bonde gate to a live candle + its settled history.

    Returns (passes: bool, checks: dict) — `checks` records every gate so the
    artifact can show WHY a name failed, not just that it did.
    """
    m = candle_metrics(row)
    h = hist
    c = {}
    c["f1_5day_low"] = m["low"] <= h["low_4_prev"]
    c["f2_dcr"] = m["dcr"] >= G["dcr_min"]
    c["f3_shadow_gt_body"] = m["published_shadow_ok"]
    c["f3b_hammer"] = m["hammer_ok"]
    c["f3c_small_body"] = m["body_ratio"] <= G["body_ratio_max"]
    # The published shadow test (o-l) > (c-o) is trivially TRUE for a red body, so the
    # gate set never tested the bar's direction. A bar that closes below its open is a
    # DOWN bar with a long lower shadow - not the reversal the screen was hunting.
    c["f3d_green_body"] = (m["close"] >= m["open"]) if G["green_body_required"] else True
    wash1 = (m["low"] / h["close_1d_ago"] - 1.0) <= G["washout_1d"]
    wash2 = ((m["close"] / h["close_3d_ago"] - 1.0) <= G["washout_decline"] or
             (m["close"] / h["close_5d_ago"] - 1.0) <= G["washout_decline"])
    c["f5_decline_washout"] = wash1 and wash2
    c["f6_adr"] = h["adr"] >= G["adr_min"]
    c["f7_price"] = m["close"] >= G["close_min"]
    c["f8_trend"] = m["close"] >= h["close_20d_ago"] * G["trend_floor"]
    # 3+ consecutive down closes into the signal bar is a slide, not an exhaustion:
    # the reversal bar has to turn AFTER a washout, not inside one.
    c["f9_down_closes"] = h["drop_days"] <= G["drop_days_max"]
    c["f_volume"] = m["volume"] >= G["volume_min"]
    # VOLUME CONVICTION (2026-12-02): the session must trade at least its own 30-session
    # average volume. The published screen ranked names on candle geometry alone, and the
    # measured edge was carried by the reversals that had volume behind them.
    c["f_volume_conviction"] = m["volume"] >= G["vol_conviction_min"] * h["avg_vol_30d"]
    c["f_minv3"] = h["minv3"] >= G["minv3_min"]
    c["f_avgvol30"] = h["avg_vol_30d"] > G["avg_vol_30d_min"]
    passes = all(c.values())
    return passes, c, m, h


def series_seam_ok(implied_prev, prev_close):
    """True when the scanner's implied prior close and the history series' prior close agree.

    The 5-day-low window comes from the history series and today's low from the scanner, so the
    two series have to be the SAME series for the comparison to mean anything. When the provider
    cannot serve the signal session (the live slot, before the close) this is the assertion that
    stands in for one series: the two closes must agree within max(0.02, 0.4%).
    """
    if implied_prev is None or prev_close is None:
        return False
    return abs(implied_prev - prev_close) <= max(0.02, prev_close * G["series_tol_pct"])


def stop_profile(m, entry):
    """Bonde's stop, the way Bonde actually places it.

    His published workflow (BreakoutsHappen, steps 4-5 of the reversal-bullish write-up):

      - you BUY at 15:55-15:58 **without a stop**;
      - "The reversal bullish stop loss goes in the next day... at the **low of the candle
        body** of the signal day", sized so the loss never exceeds **2.5%**;
      - "If you prefer to place the stop at the low of the **shadow** instead, make sure that
        level does not exceed a 2.5% loss from your purchase price."

    So the BODY LOW is the DEFAULT and the SHADOW (bar) low is an explicitly sanctioned
    ALTERNATIVE that is legal only when it is within 2.5% of the entry. Two consequences the
    old house rule got wrong, and which cost real risk lines:

      * The body low is DEGENERATE when it sits on the entry (a small body whose low IS the
        close). A stop there is meaningless - the bar's own noise takes you out - so the shadow
        low is the right level, IF it is within 2.5%.
      * When the body low IS usable, the shadow must NOT be substituted: a shadow stop further
        than 2.5% from the entry is not a legal stop at all, and Bonde's default body low
        stands. The old rule substituted the shadow low and then TIGHTENED it to the 2.5% cap,
        which published a stop Bonde would never take and could leave it inside the bar.

    A name with no legal stop is NOT a trade: `NO_LEGAL_STOP` = the body low is degenerate AND
    the shadow low is more than 2.5% away.

    Returns:
      stop                 the published stop level
      stop_basis           human-readable basis
      body_low             the body low (Bonde's default stop level)
      body_stop_pct        distance from the entry to the body low (%)
      shadow_stop_pct      distance from the entry to the bar low (%)
      body_stop_degenerate True when the body low sits on the entry
      structural           the structural level behind the published stop
      stop_capped          True when the 2.5% cap bound the stop
      stop_class           STRUCTURAL | BODY_LOW | CAPPED | NO_LEGAL_STOP
      stop_vs_bar_low_pct  signed: the published stop vs the bar low
      bar_low_vs_entry_pct the structural distance to the bar low (the real risk, uncapped)
      invalidation_level   a close below this level kills the setup
      stop_placement       when the stop goes in
    """
    body_low = min(m["open"], m["close"])
    bar_low = m["low"]
    body_pct = ((entry - body_low) / entry * 100.0) if entry else 0.0
    shadow_pct = ((entry - bar_low) / entry * 100.0) if entry else 0.0
    degenerate = body_pct <= G["body_stop_degenerate_pct"]

    if degenerate:
        if shadow_pct <= G["stop_max_pct"]:
            structural = bar_low
            basis = "shadow low (Bonde's alternative; the body low sits on the entry)"
        else:
            structural = body_low
            basis = (f"NO LEGAL STOP (body low sits on the entry; the shadow low is "
                     f"{shadow_pct:.2f}% away, over the {G['stop_max_pct']}% cap)")
    else:
        structural = body_low
        basis = "body low (Bonde's default)"

    cap_applied = bool(entry) and body_pct > G["stop_max_pct"]
    tol = max(0.005, bar_low * 0.0005)          # a cent of rounding must not create a class
    if degenerate and shadow_pct > G["stop_max_pct"]:
        stop_class = "NO_LEGAL_STOP"
        stop = round(structural, 2)             # published for reference; the row is NOT a trade
    elif cap_applied:
        stop = round(entry * (1 - G["stop_max_pct"] / 100.0), 2)
        basis += f" (tightened to the {G['stop_max_pct']}% cap)"
        stop_class = "CAPPED"
    else:
        stop = round(structural, 2)
        stop_class = "STRUCTURAL" if stop <= bar_low + tol else "BODY_LOW"
    # --- v7: the STOP VARIANTS (reference only; the headline stop above is the one that
    # is published as THE stop). stop_uncapped is Bonde's default level with NO 2.5% cap:
    # the body low when it is a real level, the bar low when the body low sits on the entry
    # (the only meaningful reference then). stop_cap35 is the same level under a 3.5%
    # max-loss cap. Both travel with every row so the cap can be MEASURED on the same
    # book instead of argued about.
    stop_uncapped = round(body_low if not degenerate else bar_low, 2)
    stop_uncapped_pct = round((entry - stop_uncapped) / entry * 100.0, 3) if entry else None
    cap35 = entry * (1 - G["stop_cap_variant_pct"] / 100.0)
    # A cap TIGHTENS a stop: the level may never sit further than the cap below the entry,
    # so the capped level is the CLOSER of the two (the higher price).
    stop_cap35 = round(max(stop_uncapped, cap35), 2)
    stop_cap35_pct = round((entry - stop_cap35) / entry * 100.0, 3) if entry else None

    return dict(
        stop=stop,
        stop_basis=basis,
        stop_uncapped=stop_uncapped,
        stop_uncapped_pct=stop_uncapped_pct,
        stop_cap35=stop_cap35,
        stop_cap35_pct=stop_cap35_pct,
        body_low=round(body_low, 2),
        body_stop_pct=round(body_pct, 3),
        shadow_stop_pct=round(shadow_pct, 3),
        body_stop_degenerate="yes" if degenerate else "no",
        structural=round(structural, 2),
        stop_capped=cap_applied,
        stop_class=stop_class,
        stop_vs_bar_low_pct=round((stop - bar_low) / bar_low * 100.0, 3) if bar_low else None,
        bar_low_vs_entry_pct=round((bar_low - entry) / entry * 100.0, 3) if entry else None,
        invalidation_level=round(bar_low, 2),
        stop_placement="next morning, after the open (Bonde buys without a stop)",
    )


def volume_conviction(m, h):
    """Trade quality: was there capitulation behind the flush?

    `vol_vs_30d_avg_pct` = the session's volume as a percentage of the 30-session mean
    (the mean of the last 30 SETTLED sessions' volume). CAPITULATION at >= 1.5x.
    Published as a number on every candidate row — a trader must know the setup lacked
    capitulation BEFORE sizing it, not in a footnote.
    """
    avg = float(h.get("avg_vol_30d") or 0)
    vol = float(m.get("volume") or 0)
    if avg <= 0:
        return dict(vol_vs_30d_avg_pct=None, capitulation="UNKNOWN", avg_vol_30d=0.0)
    pct = vol / avg * 100.0
    return dict(
        vol_vs_30d_avg_pct=round(pct, 1),
        capitulation="CAPITULATION" if pct >= G["capitulation_mult"] * 100 else "LOW_VOLUME",
        avg_vol_30d=avg,
    )



# ---------------------------------------------------------------- main
def run_settled(date_str, bridge, out_dir, dry_run=False):
    """REPLAY path: scan a PAST session from settled bars.

    Used for a delayed replay (the routine's OUTPUT section says to rebuild for the
    scheduled date). A past session cannot be scanned live, so the signal bar is the
    settled bar for that date and the artifact is flagged as a reconstruction.
    The universe comes from today's scanner (market cap / exchange / type are close
    enough for a recent date); the bars come from Nasdaq.
    """
    started = et_now()
    report = {"date": date_str, "started_et": started.isoformat(timespec="seconds"),
              "mode": "SETTLED_REPLAY", "reconstruction": True,
              "note": "past session rebuilt from settled bars - not a live scan"}
    rows, raw_rows = tv_universe()
    report["universe_rows"] = len(rows)
    report["universe_raw_rows"] = raw_rows
    tickers = [r["name"] for r in rows]

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=12) as pool:
        H = dict(pool.map(lambda t: (t, nasdaq_history(t, date_str, G["hist_sessions"] + 2,
                                                       include=True)), tickers))
    report["history_source"] = "nasdaq"
    report["shibui_latest_sessions"] = ["n/a (settled replay)"]
    report["alignment"] = dict(reference_names=0, live_hits=0, stale_hits=0,
                               live_ratio=0.0, stale_ratio=0.0)

    prelim, results = [], []
    for r in rows:
        bars = H.get(r["name"], [])
        if not bars:
            continue
        b = bars[-1]
        if str(b["date"]) != date_str:
            continue
        hm = history_metrics(bars[:-1])
        if hm is None:
            continue
        row = dict(open=b["open"], high=b["high"], low=b["low"], close=b["close"],
                   volume=b["volume"], change=0.0)
        m = candle_metrics(row)
        if m is None:
            continue
        prelim.append((r, m))
        ok, checks, mm, hh = evaluate(row, hm)
        if not ok:
            continue
        mm["checks"] = checks
        results.append(dict(ticker=r["name"], desc=r.get("description") or r["name"],
                            exchange=r.get("exchange"), sector=r.get("sector"),
                            mcap=float(r.get("market_cap_basic") or 0),
                            avg_vol_10d=float(r.get("average_volume_10d_calc") or 0),
                            change_pct=0.0, m=mm, h=hh, passes=True,
                            f1_window_source="provider_same_series"))
    report["candle_gate_survivors"] = len(prelim)
    report["passing"] = len(results)
    for x in results:
        entry = x["m"]["close"]
        prof = stop_profile(x["m"], entry)
        vol = volume_conviction(x["m"], x["h"])
        x["entry"] = round(entry, 2)
        x.update(prof)
        x.update(vol)
        x["stop_pct"] = round((entry - prof["stop"]) / entry * 100.0, 2)
        x["tail_band"] = (3.0 <= x["m"]["tail_ratio"] <= 5.0)
    # RANKING (2026-12-02): VOLUME CONVICTION first, then DCR. Ordered by DCR then ADR the
    # routine ranked a name on candle geometry alone, and the measured edge was carried by
    # the reversals with volume behind them (53-session backtest: +0.70% vs +0.18% at T+5).
    results.sort(key=lambda x: (-(x["m"]["volume"] / x["h"]["avg_vol_30d"])
                                if x["h"]["avg_vol_30d"] else 0.0,
                                -x["m"]["dcr"]))
    if not dry_run:
        os.makedirs(out_dir, exist_ok=True)
        write_csv(os.path.join(out_dir, ARTIFACT_STEM + ".csv"), results, report)
        write_md(os.path.join(out_dir, ARTIFACT_STEM + ".md"), results, report, bridge)
    print(json.dumps(report, indent=2))
    return 0, report


def run(date_str, bridge, out_dir, dry_run=False):
    started = et_now()
    report = {"date": date_str, "started_et": started.isoformat(timespec="seconds")}
    report["candle_settled"] = session_is_settled(date_str)

    today_et = started.strftime("%Y-%m-%d")
    if date_str != today_et:
        return run_settled(date_str, bridge, out_dir, dry_run=dry_run)

    # ---- 1. the live universe -------------------------------------------------
    rows, raw_rows = tv_universe()
    report["universe_rows"] = len(rows)
    report["universe_raw_rows"] = raw_rows
    if not rows:
        raise RuntimeError("TradingView universe came back empty")

    # ---- 2. shibui's latest settled close (the alignment reference) ----------
    by_ticker = {r["name"]: r for r in rows}
    ref_hist, ref_src_map = fetch_history(ALIGNMENT_TICKERS, date_str, bridge, sessions=2)
    latest = {}
    for t, bars in ref_hist.items():
        if bars:
            latest[t] = bars[-1]
    report["history_source"] = ("shibui" if ref_src_map and all(
        v == "shibui" for v in ref_src_map.values()) else "mixed/nasdaq")
    report["shibui_latest_sessions"] = sorted({str(r["date"]) for r in latest.values()})

    # ---- 3. DAY-ALIGNMENT ASSERTION -----------------------------------------
    live_hits = stale_hits = 0
    ref = {}
    for t, row in latest.items():
        r = by_ticker.get(t)
        if r is None:
            continue
        chg = float(r.get("change") or 0.0)
        denom = 1.0 + chg / 100.0
        implied_prev = float(r["close"]) / denom if denom else None
        sh = float(latest[t]["close"])
        ref[t] = (implied_prev, sh, float(r["close"]))
        if implied_prev is None:
            continue
        if abs(implied_prev - sh) <= max(0.02, sh * 0.004):
            live_hits += 1
        elif abs(float(r["close"]) - sh) <= max(0.02, sh * 0.004):
            stale_hits += 1
    n_ref = len(ref) or 1
    live_ratio = live_hits / n_ref
    stale_ratio = stale_hits / n_ref
    report["alignment"] = dict(reference_names=len(ref), live_hits=live_hits,
                                stale_hits=stale_hits, live_ratio=round(live_ratio, 4),
                                stale_ratio=round(stale_ratio, 4))
    if live_ratio >= 0.90:
        mode = "LIVE"
    elif stale_ratio >= 0.90:
        mode = "NO_SESSION"
    else:
        mode = "DEGRADED"
    report["mode"] = mode

    if mode == "NO_SESSION":
        print(f"no US session on {date_str}: the scanner is describing the session that "
              f"shibui already has ({_latest_session(report)}). Nothing to scan.")
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, ARTIFACT_STEM + ".md"), "w") as fh:
            fh.write("\n".join([
                f"# Bonde Reversal Bullish — {title_date(date_str)}",
                "",
                "## TL;DR",
                "",
                f"- **Mechanical passers: 0** — no US session on {date_str} (market holiday or "
                f"weekend); the scanner was still describing the prior session "
                f"({_latest_session(report)}).",
                "- **Ideas promoted: 0** — there is no session, so there is no signal.",
                "- **No candidates, no entry window, no alert.** The previous session's scan is "
                "NOT substituted for this one.",
                "",
                "## Candidates",
                "",
                "_No US session — no candidates._",
                "",
                "## Promoted ideas",
                "",
                "_No US session — no idea promoted._",
                "",
                "## Not promoted",
                "",
                "_No US session — nothing to review._",
                "",
                "## Bonde gate matrix",
                "",
                "_No US session — no gate matrix._",
                "",
                "## Filter funnel",
                "",
                "_No US session._",
                "",
                "## Method, source health & caveats",
                "",
                f"- **Mode: NO_SESSION.** The day-alignment assertion found the scanner "
                f"describing the session shibui already holds "
                f"({_latest_session(report)}), so there was no live session to scan "
                f"on {date_str}.",
                "- **The previous session's scan was NOT substituted.** That is the one-session "
                "lag this routine exists to avoid.",
                "",
                "| Source | Used for | Status |",
                "|---|---|---|",
                f"| TradingView public scanner | live session OHLC | ok "
                f"({report.get('universe_rows', 0)} names) |",
                f"| shibui-finance (bridge) | latest settled close | ok "
                f"(latest session {_latest_session(report)}) |",
                "",
                f"_Generated by cron #4 `reversal-bullish-3:55` · tool `tools/reversal_bullish.py` "
                f"· session {date_str} · contract `{CONTRACT_VERSION}` · `_source=mcp`_",
            ]) + "\n")
        return 3, report

    if mode == "DEGRADED":
        print(f"WARNING: session alignment could not be established "
              f"(live {live_ratio:.0%} / stale {stale_ratio:.0%}). Running degraded: the "
              f"candle may not be today's. This artifact must not be traded.", file=sys.stderr)

    # ---- 4. candle-side gates (free, no history) ----------------------------
    prelim = []
    for r in rows:
        m = candle_metrics(r)
        if m is None:
            continue
        if m["dcr"] < G["dcr_min"] or not m["published_shadow_ok"]:
            continue
        if not m["hammer_ok"] or m["body_ratio"] > G["body_ratio_max"]:
            continue
        if G["green_body_required"] and m["close"] < m["open"]:
            continue
        if m["close"] < G["close_min"]:
            continue
        if float(r.get("volume") or 0) < G["volume_min"]:
            continue
        prelim.append((r, m))
    report["candle_gate_survivors"] = len(prelim)

    # ---- 5. history-side gates ------------------------------------------------
    tickers = [r["name"] for r, _ in prelim]
    # v7: the history is fetched INCLUDING the signal session when the provider has one, so
    # the 5-day-low window and the signal bar can be read off ONE series when that is possible.
    hist, cand_src_map = fetch_history(tickers, date_str, bridge, sessions=G["hist_sessions"],
                                       include_today=True)
    # The SOURCE that matters for the artifact is the one that served the PUBLISHED
    # candidates' history. A fallback used only for a name that later failed a gate
    # never reached the artifact and must not label the run degraded.
    results = []
    seam_mismatch = []
    for r, m in prelim:
        bars = hist.get(r["name"], [])
        # v7: the provider may carry its OWN bar for the signal session. When it does, the
        # 5-day-low window and the signal bar come off ONE series. When it does not (the live
        # slot, before the close) the window is cross-provider, and the SEAM is asserted
        # instead: the scanner's implied prior close must agree with the history series'
        # prior close, or the two series are not the same series and the name is NOT published.
        provider_bar = None
        if bars and str(bars[-1]["date"]) == date_str:
            provider_bar = bars[-1]
            bars = bars[:-1]
        h = history_metrics(bars)
        if h is None:
            continue
        chg = float(r.get("change") or 0.0)
        denom = 1.0 + chg / 100.0
        implied_prev = (float(r["close"]) / denom) if denom else None
        prev_close = h["close_1d_ago"]
        if not series_seam_ok(implied_prev, prev_close):
            seam_mismatch.append(r["name"])
            continue
        window_source = "live_bar_seam_asserted"
        if provider_bar is not None:
            plo, pl = float(provider_bar["low"]), float(r["low"])
            if abs(plo - pl) <= max(0.02, pl * 0.01):
                window_source = "provider_same_series"
            else:
                seam_mismatch.append(r["name"])
                continue
        ok, checks, mm, hh = evaluate(r, h)
        mm["checks"] = checks
        results.append(dict(ticker=r["name"], desc=r.get("description") or r["name"],
                            exchange=r.get("exchange"), sector=r.get("sector"),
                            mcap=float(r.get("market_cap_basic") or 0),
                            avg_vol_10d=float(r.get("average_volume_10d_calc") or 0),
                            change_pct=float(r.get("change") or 0),
                            m=mm, h=hh, passes=ok,
                            f1_window_source=window_source))
    report["series_mismatch"] = sorted(seam_mismatch)
    report["series_mismatch_count"] = len(seam_mismatch)
    report["history_gate_survivors"] = sum(1 for x in results if x["passes"])
    results = [x for x in results if x["passes"]]
    # RANKING (2026-12-02): VOLUME CONVICTION first, then DCR. Ordered by DCR then ADR the
    # routine ranked a name on candle geometry alone, and the measured edge was carried by
    # the reversals with volume behind them (53-session backtest: +0.70% vs +0.18% at T+5).
    results.sort(key=lambda x: (-(x["m"]["volume"] / x["h"]["avg_vol_30d"])
                                if x["h"]["avg_vol_30d"] else 0.0,
                                -x["m"]["dcr"]))
    pub_srcs = {cand_src_map.get(x["ticker"], "unknown") for x in results}
    report["history_source"] = ("shibui" if pub_srcs == {"shibui"}
                                else ("nasdaq" if pub_srcs == {"nasdaq"} else "mixed"))
    report["history_fallback_tickers"] = sorted(
        t for t, v in cand_src_map.items() if v != "shibui")
    report["published_from_fallback"] = sorted(
        x["ticker"] for x in results if cand_src_map.get(x["ticker"]) != "shibui")

    # ---- 6. tiering + stops ---------------------------------------------------
    for x in results:
        entry = x["m"]["close"]
        prof = stop_profile(x["m"], entry)
        vol = volume_conviction(x["m"], x["h"])
        x["entry"] = round(entry, 2)
        x.update(prof)
        x.update(vol)
        x["stop_pct"] = round((entry - prof["stop"]) / entry * 100.0, 2)
        x["tail_band"] = (3.0 <= x["m"]["tail_ratio"] <= 5.0)
    report["passing"] = len(results)

    # ---- 7. write the artifact -------------------------------------------------
    if dry_run:
        print(json.dumps(report, indent=2))
        for x in results:
            print(x["ticker"], x["entry"], x["stop"], x["m"]["dcr"], x["h"]["adr"])
        return 0, report

    os.makedirs(out_dir, exist_ok=True)
    write_csv(os.path.join(out_dir, ARTIFACT_STEM + ".csv"), results, report)
    write_md(os.path.join(out_dir, ARTIFACT_STEM + ".md"), results, report, bridge)
    print(json.dumps(report, indent=2))
    return 0, report


CSV_COLS = ["ticker", "company", "exchange", "sector", "signal_session", "entry_price",
            "stop", "stop_basis", "stop_pct",
            "stop_uncapped", "stop_uncapped_pct", "stop_cap35", "stop_cap35_pct",
            "stop_class", "stop_capped", "stop_placement",
            "body_low", "body_stop_pct", "shadow_stop_pct", "body_stop_degenerate",
            "bar_low", "bar_high", "stop_vs_bar_low_pct", "bar_low_vs_entry_pct",
            "invalidation_level",
            "open", "high", "low", "close", "volume",
            "dcr", "body_ratio", "body_dir", "lower_shadow", "upper_shadow", "tail_ratio", "tail_in_3to5",
            "adr_pct", "drop_days", "chg_1d_pct", "chg_3d_pct", "chg_20d_pct",
            "low_5_prev", "low_4_prev", "f1_window_source",
            "market_cap", "avg_vol_30d", "vol_vs_30d_avg_pct", "capitulation", "day_tag",
            "gate_f1_5day_low", "gate_f2_dcr",
            "gate_f3_shadow_gt_body", "gate_f3b_hammer", "gate_f3c_small_body",
            "gate_f3d_green_body",
            "gate_f5_decline_washout", "gate_f6_adr", "gate_f7_price", "gate_f8_trend",
            "gate_volume", "gate_f_volume_conviction", "gate_minv3", "gate_avgvol30", "_source"]


def write_csv(path, results, report):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_COLS)
        for x in results:
            m, h, c = x["m"], x["h"], x["m"]["checks"]
            if x["stop_class"] not in STOP_CLASSES:
                raise ValueError(f"{x['ticker']}: unknown stop_class {x['stop_class']!r}")
            if x["capitulation"] not in CAPITULATION_CLASSES:
                raise ValueError(f"{x['ticker']}: unknown capitulation {x['capitulation']!r}")
            w.writerow([x["ticker"], x["desc"], x["exchange"], x["sector"], report["date"],
                        x["entry"], x["stop"], x["stop_basis"], x["stop_pct"],
                        x["stop_uncapped"], x["stop_uncapped_pct"],
                        x["stop_cap35"], x["stop_cap35_pct"],
                        x["stop_class"], "yes" if x["stop_capped"] else "no",
                        x["stop_placement"],
                        x["body_low"], x["body_stop_pct"], x["shadow_stop_pct"],
                        x["body_stop_degenerate"],
                        x["invalidation_level"], m["high"],
                        ("" if x["stop_vs_bar_low_pct"] is None else x["stop_vs_bar_low_pct"]),
                        ("" if x["bar_low_vs_entry_pct"] is None else x["bar_low_vs_entry_pct"]),
                        x["invalidation_level"],
                        m["open"], m["high"], m["low"], m["close"], int(m["volume"]),
                        round(m["dcr"], 4), round(m["body_ratio"], 4),
                        ("GREEN" if m["close"] >= m["open"] else "RED"),
                        round(m["lower_shadow"], 4), round(m["upper_shadow"], 4),
                        ("inf" if m["tail_ratio"] == float("inf") else round(m["tail_ratio"], 2)),
                        "yes" if x["tail_band"] else "no",
                        round(h["adr"] * 100, 2), h["drop_days"],
                        round((m["close"] / h["close_1d_ago"] - 1) * 100, 2),
                        round((m["close"] / h["close_3d_ago"] - 1) * 100, 2),
                        round((m["close"] / h["close_20d_ago"] - 1) * 100, 2),
                        round(h["low_5_prev"], 4), round(h["low_4_prev"], 4),
                        x.get("f1_window_source", ""),
                        int(x["mcap"]), int(h["avg_vol_30d"]),
                        ("" if x["vol_vs_30d_avg_pct"] is None else x["vol_vs_30d_avg_pct"]),
                        x["capitulation"],
                        "Day 1 (signal is the current session)", c["f1_5day_low"], c["f2_dcr"],
                        c["f3_shadow_gt_body"], c["f3b_hammer"], c["f3c_small_body"],
                        c["f3d_green_body"],
                        c["f5_decline_washout"], c["f6_adr"], c["f7_price"], c["f8_trend"],
                        c["f_volume"], c["f_volume_conviction"],
                        c["f_minv3"], c["f_avgvol30"], "mcp"])


# ---------------------------------------------------------------- artifact contract
# The agent fills the two review slots below and sets the promoted count. The checker
# (tools/check_bonde_artifact.py) fails the run if a marker is left behind or if the
# count and the number of ✅ IDEA blocks disagree.
PROMOTED_MARK = "<!-- REVIEW:PROMOTED -->"
NOT_PROMOTED_MARK = "<!-- REVIEW:NOT_PROMOTED -->"
PROMOTED_COUNT_MARK = "<!-- REVIEW:PROMOTED_COUNT -->"

SKELETON = ["TL;DR", "Candidates", "Promoted ideas", "Not promoted",
            "Bonde gate matrix", "Filter funnel", "Method, source health & caveats"]

_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"]


def title_date(date_str):
    """'Tuesday, 03 November 2026' — the title form the artifact contract fixes."""
    d = datetime.strptime(date_str, "%Y-%m-%d").date()
    return f"{_DAYS[d.weekday()]}, {d.day:02d} {_MONTHS[d.month - 1]} {d.year}"


def tldr_caveat(results):
    """The ONE caveat that changes how the candidates must be read.

    Priority: a stop conflict (NOISE_BREACH) beats a capped stop beats missing
    capitulation beats the plain timing caveat. It is computed from the data, never
    left to prose. One line, the way the fleet's reply format wants it.
    """
    dead = [x for x in results if x["stop_class"] == "NO_LEGAL_STOP"]
    if dead:
        bits = ", ".join(f"{x['ticker']} (shadow low {x['shadow_stop_pct']:.2f}% away)"
                         for x in dead[:3])
        return ("⚠ **No legal stop:** the body low sits on the entry and the shadow low is more "
                f"than 2.5% away for {bits} — Bonde's 2.5% rule leaves no stop, so "
                f"{'these names are' if len(dead) > 1 else 'that name is'} NOT a trade.")
    capped = [x for x in results if x.get("stop_capped")]
    if capped:
        x = capped[0]
        return (f"**Capped stop:** {x['ticker']}'s stop was tightened to Bonde's 2.5% max-loss cap "
                f"({x['stop']:.2f}); the structural level is {x['m']['low']:.2f} "
                f"({x['bar_low_vs_entry_pct']:.2f}% from entry).")
    tight = [x for x in results if x["stop_class"] == "BODY_LOW"]
    if tight:
        bits = ", ".join(f"{x['ticker']} (stop {x['stop']:.2f} vs bar low {x['m']['low']:.2f})"
                         for x in tight[:3])
        more = f" +{len(tight) - 3} more" if len(tight) > 3 else ""
        return ("⚠ **Body-low stop:** the published stop sits INSIDE the signal bar's own range "
                f"for {bits}{more} — it is TIGHTER than the structural level, so a retest of the "
                "bar low takes you out before the thesis resolves; the structural level is the "
                "bar low, and the stop is placed the next morning.")
    lowv = [x for x in results if x.get("capitulation") == "LOW_VOLUME"]
    if lowv:
        x = lowv[0]
        return (f"**No capitulation:** {x['ticker']} traded {x['vol_vs_30d_avg_pct']:.0f}% of its "
                f"30-session average volume — the flush lacked conviction; size the position for "
                f"that, not for a capitulation flush.")
    return ("**The candle is read at ~15:55 ET** — the 16:00 print can still move the close, the "
            "DCR and the stop.")


def _md_candidates_table(results):
    """One table, one row per name — every gate/metric/stop column the contract requires."""
    out = []
    A = out.append
    A("| Ticker | Company | Entry | Stop | Stop % | Stop uncapped | Stop @3.5% | Stop class | "
      "Stop basis | Body low | "
      "Bar low | Bar high | Stop vs bar low | DCR | Body | Body dir | Lower shdw | Tail | ADR | "
      "Drop days | 1-day chg | Vol vs 30d avg | Capitulation | Mkt cap |")
    A("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for x in results:
        m, h = x["m"], x["h"]
        tail = "inf" if m["tail_ratio"] == float("inf") else f"{m['tail_ratio']:.2f}x"
        svbl = ("n/a" if x["stop_vs_bar_low_pct"] is None
                else f"{x['stop_vs_bar_low_pct']:+.2f}%")
        vol = ("n/a" if x.get("vol_vs_30d_avg_pct") is None
               else f"{x['vol_vs_30d_avg_pct']:.0f}%")
        basis = ("none" if x["stop_class"] == "NO_LEGAL_STOP"
                 else ("shadow" if "shadow low" in x["stop_basis"] else "body"))
        if x.get("stop_capped"):
            basis += "+cap"
        A(f"| **{x['ticker']}** | {x['desc']} | **{x['entry']:.2f}** | {x['stop']:.2f} | "
          f"{x['stop_pct']:.2f}% | {x['stop_uncapped']:.2f} | {x['stop_cap35']:.2f} | "
          f"`{x['stop_class']}` | {basis} | {x['body_low']:.2f} | "
          f"{m['low']:.2f} | {m['high']:.2f} | "
          f"{svbl} | {m['dcr']:.3f} | {m['body_ratio']:.3f} | "
          f"{'GREEN' if m['close'] >= m['open'] else 'RED'} | "
          f"{m['lower_shadow']:.2f} | {tail}{' ✓' if x['tail_band'] else ''} | "
          f"{h['adr']*100:.2f}% | {h['drop_days']} | "
          f"{(m['close']/h['close_1d_ago']-1)*100:+.2f}% | {vol} | "
          f"{x['capitulation']} | ${x['mcap']/1e9:.2f}B |")
    return out


def write_md(path, results, report, bridge):
    a = report["date"]
    L = []
    A = L.append
    A(f"# Bonde Reversal Bullish — {title_date(a)}")
    A("")
    if report.get("mode") == "DEGRADED":
        A("> **DEGRADED RUN — do not trade this.** The session could not be pinned down; the "
          "candle may not be today's.")
        A("")
    A("## TL;DR")
    A("")
    settled = bool(report.get("candle_settled"))
    entry_note = ("entry = the settled 16:00 ET close (the screen was read after the bell)."
                  if settled else "entry 15:58–16:00 ET.")
    A(f"- **Mechanical passers: {report.get('passing', 0)}** of "
      f"{report.get('universe_rows', 0)} names scanned · mode **{report.get('mode')}** · "
      f"signal session **{a}** · {entry_note}")
    A(f"- **Ideas promoted: 0** {PROMOTED_COUNT_MARK} — _pending the discretionary review; set "
      f"this count to the number of ✅ IDEA blocks below._")
    A(f"- {tldr_caveat(results)}")
    A("")
    A("## Candidates")
    A("")
    # The Candidates section is a TABLE even when it is empty. The contract's gate
    # (tools/check_bonde_artifact.py) asserts the table's columns exist on EVERY
    # artifact, so a zero-passer day must still publish the header row - the CSV
    # already publishes its header with zero rows, and the two files must not
    # disagree about the candidate set. The note below explains the emptiness.
    # The header is data-independent, so an empty run's Candidates section is
    # byte-identical whatever the tape did.
    for line in _md_candidates_table(results):
        A(line)
    if not results:
        A("")
        A("_No name passed every gate today._")
    A("")
    A("## Promoted ideas")
    A("")
    A(PROMOTED_MARK)
    A("_No idea promoted yet — the discretionary review has not been written. Replace the marker "
      "above with one block per promoted name:_")
    A("")
    A("```")
    A("### ✅ IDEA 1 — TICKER (Company) · entry X.XX · stop Y.YY (-2.50%) · "
      "stop_uncapped Z.ZZ · stop@3.5% W.WW · stop_class "
      "NOISE_BREACH · vol 63% of 30d avg (LOW_VOLUME) · Day 1")
    A("**Catalyst:** <named, dated>")
    A("**Invalidated if** <price> closes below <level> / <named event> does not happen by <date>.")
    A("```")
    A("")
    A("## Not promoted")
    A("")
    A(NOT_PROMOTED_MARK)
    A("_No candidate reviewed yet. One line per non-promoted candidate: the mechanical gate it "
      "passed, the reason it was not promoted, and its invalidation test._")
    A("")
    A("## Bonde gate matrix")
    A("")
    if not results:
        A("_No candidates._")
    else:
        A("| Ticker | 1. 5-day low | 2. DCR ≥ .60 | 3. shadow > body | 3b. hammer | "
          "3c. body ≤ .30 | 3d. green body | 5. decline + washout | 6. ADR ≥ 2% | 7. price ≥ $5 | 8. trend | "
          "9. ≤2 down closes | vol | vol conv | minv3 | avolv30 |")
        A("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for x in results:
            c = x["m"]["checks"]
            A(f"| {x['ticker']} | " + " | ".join(
                ("✓" if c[k] else "✗") for k in
                ("f1_5day_low", "f2_dcr", "f3_shadow_gt_body", "f3b_hammer", "f3c_small_body",
                 "f3d_green_body",
                 "f5_decline_washout", "f6_adr", "f7_price", "f8_trend", "f9_down_closes",
                 "f_volume", "f_volume_conviction", "f_minv3", "f_avgvol30")) + " |")
    A("")
    A("## Filter funnel")
    A("")
    A("| Step | Filter | Left |")
    A("|---|---|---|")
    for s, f, n in [
        ("1", "NYSE/NASDAQ/AMEX, type=stock, mcap > $5B, close ≥ $5, avg vol(10d) > 1M",
         report.get("universe_rows", 0)),
        ("2", "DCR ≥ 0.60 (close in the top 40% of the day's range)",
         report.get("candle_gate_survivors", 0)),
        ("3", "+ published shadow > body, hammer (lower ≥ 2× upper), body ≤ 0.30, GREEN BODY (close ≥ open), volume ≥ 290k",
         report.get("candle_gate_survivors", 0)),
        ("4", "+ 5-day low, decline+washout, ADR ≥ 2%, trend, ≤2 consecutive down closes, minv3, "
               "avg vol 30d, VOLUME ≥ " + str(int(1.0 * 100)) + "% of the 30-session mean",
         report.get("passing", 0)),
    ]:
        A(f"| {s} | {f} | {n} |")
    A("")
    A("## Method, source health & caveats")
    A("")
    al = report.get("alignment", {})
    if report.get("mode") == "SETTLED_REPLAY":
        A(f"- **This is a RECONSTRUCTION, not a live scan.** It was rebuilt at "
          f"{report.get('started_et','')} from the settled bars for {a}, because the live scanner "
          f"can only describe the CURRENT session. The entry it describes was that session's "
          f"close — it is a planning artifact for {a}, not a signal for today.")
    else:
        A(f"- **Session alignment — proof this scan is for today:** TV implied previous close vs "
          f"shibui's latest settled close: **{al.get('live_hits', 0)}/"
          f"{al.get('reference_names', 0)} agree** ({al.get('live_ratio', 0):.1%}) → mode "
          f"**{report.get('mode')}**. The scanner's session is pinned before any gate is applied.")
    A(f"- **The signal is TODAY's live candle, not yesterday's.** The routine proves this at "
      f"runtime (alignment above); it no longer resolves the screen date as \"shibui's latest "
      f"settled date\", which was a one-session lag.")
    if settled:
        A("- **The candle was read AFTER the 16:00 ET bell — these are the settled "
          f"{a} numbers.** TradingView's daily bar finalizes late (measured 2026-11-10: the "
          "16:02 ET and 16:04 ET reads still carried a PRE-AUCTION print; only the 16:23 ET read "
          "carried the official close), so a post-close read must be cross-checked against the "
          "`market-recap get_quotes` close (`as_of` 16:00:00 ET) before it is published. If the "
          "two disagree by more than ~0.3%, the bar is not settled yet — re-read.")
        A("- **`v ≥ 290,000` is judged on the FULL day's volume** — the read is post-close, so no "
          "name was excluded for clearing 290k only in the last minutes.")
    else:
        A("- **The candle is read at ~15:55 ET, five minutes before the close.** The 16:00 print "
          "can change the close, the DCR and the stop. Treat the entry as the 16:00 close.")
        A("- **`v ≥ 290,000` uses a partial day's volume** (as of ~15:55 ET). A name that clears "
          "290k only after the close was wrongly excluded.")
    A("- **ADR(20) is computed over the 20 SETTLED sessions before today**, not over a window that "
      "includes the incomplete live bar.")
    if settled:
        A("- **`vol_vs_30d_avg_pct` compares the FULL day's volume with the full-day 30-session "
          "mean** (both settled), so no partial-day discount applies. `capitulation = "
          "CAPITULATION` at ≥ 150% of that mean, `LOW_VOLUME` below it.")
    else:
        A("- **`vol_vs_30d_avg_pct` compares a partial day's volume with a full-day 30-session "
          "mean**, so it reads slightly low at 15:55 ET. `capitulation = CAPITULATION` at ≥ 150% "
          "of that mean, `LOW_VOLUME` below it.")
    A("- **The market-cap gate uses TradingView's live `market_cap_basic`**, not shibui's "
      "`valuation` table, which stores stale rows per symbol and can admit a phantom name if the "
      "cap filter is applied before the latest-row pick.")
    A("- **\"Prefer higher priced stocks\" is a ranking preference, not a filter** — the published "
      "gate is `c >= 5`; names are ordered by VOLUME CONVICTION (`vol_vs_30d_avg_pct`, "
      "descending) then DCR, because the measured edge is carried by the reversals that "
      "had volume behind them, not by candle geometry alone.")
    A("- **The volume-conviction gate (2026-12-02): the session must trade at least its own "
      "30-session average volume** (`vol_vs_30d_avg_pct` >= 100), and the candidates are "
      "RANKED by that ratio. Over 53 sessions (2026-09-16 -> 2026-11-30), traded on Bonde's "
      "own stop rule, this lifted the 5-day mean from +0.18% (95% CI [-0.24, +0.67] - "
      "indistinguishable from zero) to +0.70% ([+0.02, +1.51]).")
    A("- **A 15:55 read UNDERSTATES volume.** The closing auction adds roughly 10% of the "
      "day's shares after the read (measured across 51 published rows: 90.9% of the "
      "30-session mean live vs 100.3% settled; the worst gaps on heavy auction names - "
      "MKSI 52% -> 101%, DLTR 47% -> 96%). The volume gate is judged on the LIVE volume, so "
      "it is STRICTER than the settled test; a name sitting just under 100% live may well "
      "have cleared it at the close.")
    A("- **`stop_class` is published on every row, not buried in prose.** `STRUCTURAL` = the "
      "published stop IS the signal bar's low, the level where the exhaustion thesis is "
      "structurally dead; `BODY_LOW` = the published stop is Bonde's default body low, which sits "
      "INSIDE the bar's own range and is therefore tighter than the structural level; `CAPPED` = "
      "the 2.5% max-loss cap bound the stop; `NO_LEGAL_STOP` = no stop Bonde's rule accepts, so "
      "the name is not a trade. `stop_vs_bar_low_pct` is signed: positive = the stop is ABOVE the "
      "bar low (inside the bar).")
    A("- **The 5-day-low window is ONE series (v7, 2026-12-18).** The window (the prior four "
      "settled sessions' lows) and the signal bar are read off the same provider's series when "
      "the provider carries the session's own bar; when it does not (the live slot, before the "
      "close) the seam is ASSERTED instead - the scanner's implied prior close must agree with "
      "the history series' prior close within max(0.02, 0.4%), and a name that disagrees is "
      "NOT published. Measured 2026-12-17 across 786 names: the scanner and an independent "
      "settled series agree on 99.6% of them; the exceptions are corporate actions and stale "
      "prints, exactly the cases where a mixed-series 5-day low is meaningless. `low_4_prev` "
      "(the window the gate uses) and `low_5_prev` (the five-session minimum) are both "
      "published, and `f1_window_source` says which series each row was judged on.")
    A("- **The stop travels with its two VARIANTS (v7, 2026-12-18).** `stop` is THE stop - "
      "Bonde's rule with the 2.5% max-loss cap. `stop_uncapped` is his default level with no "
      "cap (the body low, or the bar low when the body low sits on the entry), and "
      "`stop_cap35` is the same level under a 3.5% cap. Both are reference-only: they exist so "
      "the cap can be MEASURED on the same book instead of argued about.")
    A("- **The stop rule is Bonde's, not the house's.** His default is the **low of the candle "
      "body** of the signal day; the shadow (bar) low is his explicitly sanctioned ALTERNATIVE "
      "and is legal only when it is within 2.5% of the purchase price. So the body low is used "
      "whenever it is a real level, and the shadow low is used only when the body low is "
      "degenerate (it sits on the entry). A shadow low more than 2.5% away is not a legal stop, "
      "so the body low stands. `body_low`, `body_stop_pct`, `shadow_stop_pct` and "
      "`body_stop_degenerate` are published on every row so both levels are visible.")
    A("- **The stop is placed the NEXT MORNING, not at the entry.** Bonde buys at 15:55-15:58 "
      "**without a stop** and puts the stop in the next morning, after the open, at the level "
      "above. So the published stop is a LEVEL to take the next session, not an order resting on "
      "the 15:58 fill, and the signal bar's own low (printed before the stop existed) does not "
      "count as a breach of it.")
    A("- **Bonde's discretionary step is mandatory**: the mechanical screen returns candidates, "
      "then the review reduces them to **1–3 ideas** (\"no catalyst, no trade\", \"the reversal bar "
      "has to jump off the chart\"). Every promoted idea carries a named catalyst and an "
      "invalidation test.")
    A("")
    A("| Source | Used for | Status |")
    A("|---|---|---|")
    A(f"| TradingView public scanner | live session OHLC for the universe | ok "
      f"({report.get('universe_rows', 0)} names) |")
    hist_src = report.get("history_source", "shibui")
    fb_tickers = report.get("history_fallback_tickers", []) or []
    pub_fb = report.get("published_from_fallback", []) or []
    if hist_src == "shibui":
        A(f"| shibui-finance (bridge) | settled history, latest close | ok "
          f"(latest session {_latest_session(report)}) |")
    elif pub_fb:
        A(f"| shibui-finance (bridge) | settled history, latest close | **degraded** — settled "
          f"history for {len(pub_fb)} PUBLISHED candidate(s) ({', '.join(pub_fb)}) came from the "
          f"documented **nasdaq** fallback, not the bridge |")
    else:
        A(f"| shibui-finance (bridge) | settled history, latest close | ok for every PUBLISHED "
          f"candidate (the day-alignment check resolved against shibui's latest settled close) |")
    A("| market-recap (bridge) | market state / index backdrop | not used by this screen \u2014 "
      "the day-alignment proof is the TradingView + shibui pair |")
    mm_n = report.get("series_mismatch_count", 0)
    if mm_n:
        A(f"| series seam (v7) | scanner close vs history series | **{mm_n} name(s) withheld** "
          f"({', '.join((report.get('series_mismatch') or [])[:10])}) - the two series disagree "
          f"on the prior close, so their 5-day-low window is not comparable |")
    else:
        A("| series seam (v7) | scanner close vs history series | ok - every published name's "
          "prior close agrees across the two series |")
    if fb_tickers:
        A("")
        A(f"_history note: {len(fb_tickers)} ticker(s) had no shibui history and were served by the "
          f"documented nasdaq fallback ({', '.join(fb_tickers[:10])}"
          f"{'…' if len(fb_tickers) > 10 else ''}); "
          + ("none of them was published, so no published row's history was degraded."
             if not pub_fb else
             f"{len(pub_fb)} of them reached the artifact."))
    if pub_fb:
        A("")
        A(f"degraded_sources: 1 (shibui-finance settled history — the documented nasdaq fallback "
          f"served {len(pub_fb)} published candidate(s))")
    A("")
    A(f"_Generated by cron #4 `reversal-bullish-3:55` · tool `tools/reversal_bullish.py` · "
      f"session {a} · contract `{CONTRACT_VERSION}` · `_source=mcp`_")
    with open(path, "w") as fh:
        fh.write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--bridge", default="/workspace/mcp_bridge.py")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    date_str = args.date or et_now().strftime("%Y-%m-%d")
    out_dir = args.out_dir or f"/workspace/daily-screens/{date_str}"
    code, report = run(date_str, args.bridge, out_dir, dry_run=args.dry_run)
    print(f"exit={code} mode={report.get('mode')} passing={report.get('passing')}")
    sys.exit(code)


if __name__ == "__main__":
    main()
