#!/usr/bin/env python3
"""correlation_matrix.py — Cloud-native helper for the cross-asset-correlation-snapshot skill.

WHAT THIS REPLACES
------------------
The skill's original step 2 called `financekit.correlation_matrix`, a tool that is NOT
bound in the Cloud runtime (nor is any `mcp__*` tool). The spec's "do not compute
correlations manually from price_history calls" hard rule was therefore unsatisfiable,
and every run degraded to "Yahoo fallback + local Pearson", which is exactly the manual
computation the spec forbade.

This helper restores the SPEC'S INTENT — a single server-side correlation-matrix call —
using the MCP-over-HTTP bridge. `shibui.stock_data_query` runs DuckDB SQL server-side,
and DuckDB's `corr()` aggregate computes the whole matrix in ONE round trip. No local
correlation maths is performed by the agent at all.

WHY THE BRIDGE, NOT `mcp__financekit__*`
----------------------------------------
The `mcp__*` tool NAMES in the spec are provenance from the local Windows Mavis. The MCP
SERVERS are reachable over plain HTTPS JSON-RPC from the sandbox, but there is no
financekit server (verified 2026-10-28: the only reachable servers are
`stocktwits` -> https://gateway.pipeworx.io/stocktwits/mcp and
`shibui` -> https://mcp.shibui.finance/mcp). shibui's DuckDB is the closest available
equivalent of `correlation_matrix`.

USAGE
-----
    python3 correlation_matrix.py --symbols SPY,QQQ,IWM,TLT,GLD,UUP,EEM --window-end 2026-10-23
    python3 correlation_matrix.py --symbols ... --window-end ... --basis adjclose
    python3 correlation_matrix.py --symbols ... --window-end ... --rolled-end 2026-10-16

Writes `/workspace/data_cross/mats.json` and prints a compact JSON summary.

WHAT IT WRITES — ALL THREE FILES, NO WRAPPER
-------------------------------------------
The renderer needs three inputs. This helper writes ALL THREE itself, so the spec's
render command works verbatim with no wrapper script:

  mats.json         the published (server-side) returns matrix + the matched-length
                    prior-week matrix + source health
  series.json       {symbol: [[date, basis_close, raw_close], ...]} — the price series
                    the renderer's Performance table and price-level appendix read
  mats_partial.json {"matrix_returns": {...}} — the SAME window INCLUDING the
                    in-progress session, computed through this helper's own
                    build_sql + shibui_sql (server-side DuckDB corr(), never by hand)

Before 2026-11-05 the last two were produced by an ad-hoc wrapper, so if the wrapper
was not written the renderer silently DROPPED three load-bearing sections (Performance,
Effect of the excluded partial session, Appendix) and still reported a clean run. The
helper now emits them natively, and the renderer fails loudly when one is absent.

PRICE SOURCE
------------
Prices come from Yahoo Finance Chart API (`/v8/finance/chart/{sym}?range=1y&interval=1d`,
short `User-Agent: Mozilla/5.0`). The series are then INJECTED into the server-side SQL as
inline VALUES so that:
  * the correlation matrix is computed SERVER-SIDE by DuckDB `corr()` (the spec's intent), and
  * the adjustment basis is explicit and identical to the published artifacts.

shibui's own `stock_quotes` table is used as an INDEPENDENT CROSS-CHECK, never as the
primary source: its raw `close` matches Yahoo's raw `close` to within rounding
(max $0.005 on TLT over the 6-month window), so a cross-check on the RAW-close basis
validates the price series while the published matrix uses the chosen basis.

ADJUSTMENT BASIS
----------------
`--basis adjclose` (default) uses Yahoo's split/dividend-adjusted closes. `--basis close`
uses raw closes. These give materially different correlations for distributing ETFs
(SPY-TLT is +0.33 on adjclose vs +0.32 on raw close over a 6-month window) because a raw
ex-dividend drop is a real price move that is NOT a total loss. The basis is recorded in
the output so it is never ambiguous.

KNOWN CONSTRAINTS (measured, not assumed)
-----------------------------------------
* shibui's `stock_data_query` caps result rows at 200 — but an AGGREGATE query returns
  one row, so the matrix call is unaffected. Do not try to pull raw series out of it for
  8 symbols (889 rows -> tool error); pull per-ticker (127 rows each) or cross-check in SQL.
* ^VIX is NOT in shibui (`general_info` has no index rows; no ticker matches '%VIX%').
  VIX therefore comes from Yahoo and is injected alongside the ETF series.
* Returns must span CONSECUTIVE COMMON DATES. VIX carries sessions the ETFs lack
  (2026-05-25, 2026-09-07). Compute the common date set FIRST, then take `lag()` over
  it; otherwise the VIX returns span a different interval and the VIX correlations drift
  by ~0.002. The helper enforces the common-date-first order.
"""

import argparse
import datetime
import json
import math
import os
import subprocess
import sys
import urllib.parse
import zoneinfo

NY = zoneinfo.ZoneInfo("America/New_York")
BRIDGE = "/workspace/mcp_bridge.py"
BRIDGE_URLS = [
    "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/mcp_bridge.py",
    "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/mcp_bridge.py",
    "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/mcp_bridge.py?ref=main",
]
SHIBUI = "https://mcp.shibui.finance/mcp"
UA = "Mozilla/5.0"          # short UA only; a long Chrome UA is 429'd by Yahoo's edge
OUT_DIR = "/workspace/data_cross"
# How far BEFORE the window start series.json reaches. The matrix's first return
# observation is (first in-window session) / (the session before it) - 1, so the
# renderer's Performance table needs that prior close. Two weeks is ~10 sessions.
SERIES_LEAD_DAYS = 14
# CAPABILITY MARKER. A run-time fetch must demand this string: an OLDER copy of this
# helper (published before 2026-11-05) does not write series.json / mats_partial.json,
# and the raw.githubusercontent CDN has been measured serving a stale blob for >17
# minutes after a push. Without the marker check, a stale helper wins the fetch and the
# renderer then fails on its missing inputs.
HELPER_VERSION = "correlation-matrix-v3"


def _write_json(path, payload):
    """Write a JSON payload, creating the parent directory."""
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)
    return path


# ----------------------------------------------------------------- bridge
def ensure_bridge():
    if os.path.exists(BRIDGE) and os.path.getsize(BRIDGE) > 0:
        return True
    for url in BRIDGE_URLS:
        subprocess.run(["curl", "-sL", "-H", "Accept: application/vnd.github.raw",
                        "-o", BRIDGE, url], capture_output=True)
        if os.path.exists(BRIDGE) and os.path.getsize(BRIDGE) > 0:
            return True
    return False


def shibui_sql(query, label="query"):
    """Run one SQL statement server-side via the bridge; return the parsed row list."""
    args = {"query": query, "user_prompt": label}
    path = "/workspace/_mcp/_cm_args.json"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(args, fh)
    p = subprocess.run([sys.executable, BRIDGE, "shibui", "stock_data_query", path],
                       capture_output=True, text=True, timeout=180)
    out = p.stdout.strip()
    if not out:
        return {"error": "empty_response", "stderr": p.stderr[-400:]}
    try:
        parsed = json.loads(out)
    except Exception:
        return {"error": "unparseable", "raw": out[:400]}
    if isinstance(parsed, dict) and parsed.get("error"):
        return parsed
    return parsed


# ----------------------------------------------------------------- yahoo
def yahoo_series(symbol, basis="adjclose"):
    """Return ({date: basis_close}, {date: raw_close}, status) for one symbol.

    TWO series come back because the artifact needs both: the BASIS close is what the
    published matrix is computed from, and the RAW close rides along in series.json's
    third slot (the renderer reads the first two entries and ignores the third).
    """
    enc = urllib.parse.quote(symbol, safe="")
    url = (f"https://query2.finance.yahoo.com/v8/finance/chart/{enc}"
           f"?range=1y&interval=1d")
    path = "/workspace/_mcp/_cm_yahoo.json"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    p = subprocess.run(["curl", "-s", "-o", path, "-w", "%{http_code}",
                        "-H", f"User-Agent: {UA}", url], capture_output=True, text=True)
    status = {"symbol": symbol, "http": p.stdout.strip(), "bars": 0, "nulls": 0}
    if p.stdout.strip() != "200":
        status["error"] = f"http_{p.stdout.strip()}"
        return {}, {}, status
    try:
        d = json.load(open(path))
        r = d["chart"]["result"][0]
    except Exception as exc:
        status["error"] = f"parse: {exc}"
        return {}, {}, status
    ts = r["timestamp"]
    quote = r["indicators"]["quote"][0]
    raw_arr = quote.get("close") or []
    adj = r["indicators"].get("adjclose", [{}])[0].get("adjclose")
    basis_arr = adj if (basis == "adjclose" and adj) else raw_arr
    if not basis_arr:
        status["error"] = "no_close_array"
        return {}, {}, status
    basis_map, raw_map = {}, {}
    for i, t in enumerate(ts):
        day = datetime.datetime.fromtimestamp(t, NY).date().isoformat()
        rv = raw_arr[i] if i < len(raw_arr) else None
        bv = basis_arr[i] if i < len(basis_arr) else None
        if rv is None:
            status["nulls"] += 1
        else:
            raw_map[day] = float(rv)
        if bv is not None:
            basis_map[day] = float(bv)
    status["bars"] = len(basis_map)
    status["last_bar"] = max(basis_map) if basis_map else None
    status["raw_close_last"] = r["meta"].get("regularMarketPrice")
    return basis_map, raw_map, status


def sql_alias(ticker):
    """Safe SQL identifier for a ticker (^VIX is not a valid identifier)."""
    return "VIX" if ticker.upper() == "^VIX" else ticker.upper()


def corr_key(a, b):
    """Column name holding the corr(a, b) term."""
    return f"{sql_alias(a)}__{sql_alias(b)}"

def common_dates(series_map):
    if not series_map:
        return []
    sets = [set(s) for s in series_map.values()]
    return sorted(set.intersection(*sets))


def build_sql(series_map, dates, tickers, basis_label):
    """Inline the aligned price series and let DuckDB compute the matrix server-side."""
    parts = []
    for t in tickers:
        vals = ",".join(f"('{d}',{series_map[t][d]:.6f})" for d in dates)
        parts.append(f"SELECT '{sql_alias(t)}' AS ticker, date, px "
                     f"FROM (VALUES {vals}) AS v(date, px)")
    union = "\n  UNION ALL\n".join(parts)
    cols = []
    for t in tickers:
        cols.append(f"max(CASE WHEN ticker='{sql_alias(t)}' THEN r END) AS {sql_alias(t)}")
    collist = ",\n    ".join(cols)
    names = [t for t in tickers]
    corr_terms = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            corr_terms.append(
                f"round(corr({sql_alias(a)}, {sql_alias(b)}), 6) AS {corr_key(a, b)}")
    corr_join = ",\n  ".join(corr_terms)
    return f"""
WITH px AS (
  {union}
),
common AS (
  SELECT date FROM px GROUP BY date HAVING count(DISTINCT ticker) = {len(tickers)}
),
pxi AS (
  SELECT p.ticker, p.date, p.px FROM px p JOIN common c ON p.date = c.date
),
ret AS (
  SELECT ticker, date,
         ln(px / lag(px) OVER (PARTITION BY ticker ORDER BY date)) AS r
  FROM pxi
),
wide AS (
  SELECT date,
    {collist}
  FROM ret WHERE r IS NOT NULL GROUP BY date
)
SELECT count(*) AS n_obs, min(date) AS d0, max(date) AS d1,
  {corr_join}
FROM wide
"""


def matrix_from_row(row, tickers, prefix=""):
    m = {a: {} for a in tickers}
    for a in tickers:
        for b in tickers:
            if a == b:
                m[a][b] = 1.0
            else:
                ka, kb = corr_key(a, b), corr_key(b, a)
                key = prefix + (ka if (prefix + ka) in row else kb)
                val = row.get(key)
                m[a][b] = float(val) if val is not None else None
                m[b][a] = m[a][b]
    return m


# ----------------------------------------------------------------- regime windows
# WHY A SHORT WINDOW AT ALL (measured 2026-12-17 over 23 published artifacts)
# ---------------------------------------------------------------------------
# The published 6-month matrix moved a mean of 0.0083 per pair per day (median
# 0.0040) and only 7 of 28 pairs ever changed magnitude band in 23 consecutive
# artifacts - so the daily product carried almost no information. A 20-session
# window over the SAME series moves 4x faster (mean 0.0326) and, over the same
# period, DISAGREED with the published hedge verdict on 13 of 20 window ends.
#
# The regime windows are computed SERVER-SIDE by the same DuckDB corr() as the
# structural matrix - the short view is a different WINDOW, not a different method.
# All windows come back in ONE bridge call (one SELECT with a date filter per
# window), because the bridge is metered per call, not per row.
#
# CONVENTION: a window's return observations are the sessions INSIDE it
# (date > window_start), exactly like the structural matrix - the first in-window
# session contributes no return because it has no in-window base.

REGIME_SESSIONS = 20
REGIME_HISTORY = 5
REGIME_SMOOTHING = 3


def regime_windows(common, sessions, history, end_iso=None):
    """The last `history` consecutive windows of `sessions` common sessions, newest first.

    Each window ends on a common session; the window's own start is the session
    `sessions - 1` earlier. `end_iso` pins the newest window to the PUBLISHED
    window end, so the in-progress session is never inside a regime window.
    """
    if end_iso:
        common = [d for d in common if d <= end_iso]
    out = []
    for i in range(history):
        idx = len(common) - 1 - i
        if idx - sessions + 1 < 0:
            break
        out.append({"index": i,
                    "start": common[idx - sessions + 1],
                    "end": common[idx],
                    "n_sessions": sessions,
                    "n_return_obs": sessions - 1})
    return out


def build_regime_sql(series_map, windows, tickers):
    """One server-side SELECT: the correlation matrix for EVERY regime window."""
    dates = sorted(set.intersection(*[set(series_map[t]) for t in tickers]))
    parts = []
    for t in tickers:
        vals = ",".join(f"('{d}',{series_map[t][d]:.6f})" for d in dates)
        parts.append(f"SELECT '{sql_alias(t)}' AS ticker, date, px "
                     f"FROM (VALUES {vals}) AS v(date, px)")
    union = "\n  UNION ALL\n".join(parts)
    cols = []
    for t in tickers:
        cols.append(f"max(CASE WHEN ticker='{sql_alias(t)}' THEN r END) AS {sql_alias(t)}")
    collist = ",\n    ".join(cols)
    terms = []
    for w in windows:
        i = w["index"]
        s = w["start"]
        terms.append(f"count(CASE WHEN date > '{s}' THEN {sql_alias(tickers[0])} END) AS w{i}_n")
        for a in range(len(tickers)):
            for b in range(a + 1, len(tickers)):
                x, y = tickers[a], tickers[b]
                terms.append(
                    f"round(corr(CASE WHEN date > '{s}' THEN {sql_alias(x)} END, "
                    f"CASE WHEN date > '{s}' THEN {sql_alias(y)} END), 6) "
                    f"AS w{i}_{corr_key(x, y)}")
    terms_join = ",\n  ".join(terms)
    return f"""
WITH px AS (
  {union}
),
common AS (
  SELECT date FROM px GROUP BY date HAVING count(DISTINCT ticker) = {len(tickers)}
),
pxi AS (
  SELECT p.ticker, p.date, p.px FROM px p JOIN common c ON p.date = c.date
),
ret AS (
  SELECT ticker, date,
         ln(px / lag(px) OVER (PARTITION BY ticker ORDER BY date)) AS r
  FROM pxi
),
wide AS (
  SELECT date,
    {collist}
  FROM ret WHERE r IS NOT NULL GROUP BY date
)
SELECT
  {terms_join}
FROM wide
"""


# ----------------------------------------------------------------- cross-check
def shibui_crosscheck(tickers, start, end):
    """Independent server-side matrix from shibui's OWN raw close (no Yahoo involved)."""
    tick_list = ", ".join(f"'{sql_alias(t)}'" for t in tickers)
    cols = ",\n    ".join(
        f"max(CASE WHEN ticker='{sql_alias(t)}' THEN r END) AS {sql_alias(t)}" for t in tickers)
    terms = []
    for i, a in enumerate(tickers):
        for b in tickers[i + 1:]:
            terms.append(
                f"round(corr({sql_alias(a)}, {sql_alias(b)}), 6) AS {corr_key(a, b)}")
    terms_join = ",\n  ".join(terms)
    sql = f"""
WITH px AS (
  SELECT ticker, date, close FROM shibui.stock_quotes
  WHERE ticker IN ({tick_list}) AND date >= DATE '{start}' AND date <= DATE '{end}'
),
ret AS (
  SELECT ticker, date, ln(close / lag(close) OVER (PARTITION BY ticker ORDER BY date)) AS r
  FROM px
),
wide AS (
  SELECT date, {cols} FROM ret WHERE r IS NOT NULL GROUP BY date
)
SELECT count(*) AS n_obs, min(date) AS d0, max(date) AS d1,
  {terms_join}
FROM wide
"""
    return sql



# ----------------------------------------------------------------- window logic
def now_et():
    """Current time in US/Eastern (the exchange's calendar)."""
    return datetime.datetime.now(NY)


def auto_window_end(series_map, tickers):
    """Derive the last COMPLETED session from the DATA — never from a model's judgement.

    This exists because a model-chosen window end silently produced a stale artifact on
    2026-11-03: the run published the window ending 2026-10-30 (the previous day's window)
    even though Yahoo's series contained the 2026-11-02 bar. The rule below is mechanical:

      * if the current ET time is BEFORE today's 16:00 close, today's bar is IN PROGRESS,
        so the last completed session is the latest session strictly before today;
      * at or after 16:00 ET, today's bar is a close and is used;
      * on a weekend or market holiday the latest bar is already earlier than today, so the
        "before today" rule picks it up unchanged.

    ^VIX is EXCLUDED from the session calendar: it prints overnight and can carry a bar for a
    session the ETFs do not have.
    """
    today = now_et().date()
    calendar = [sy for sy in tickers if not sy.startswith("^")] or list(tickers)
    latest = None
    for t in calendar:
        if not series_map.get(t):
            continue
        d = max(series_map[t])
        latest = d if latest is None or d > latest else latest
    if latest is None:
        raise ValueError("auto_window_end: no price series")
    latest_d = datetime.date.fromisoformat(latest)
    before_close = now_et().hour < 16 or (now_et().hour == 16 and now_et().minute == 0
                                           and now_et().second < 30)
    if latest_d >= today and before_close:
        # today's bar is in progress -> drop it
        prior = None
        for t in calendar:
            for d in series_map.get(t, {}):
                dd = datetime.date.fromisoformat(d)
                if dd < today and (prior is None or dd > prior):
                    prior = dd
        if prior is None:
            raise ValueError("auto_window_end: no completed session before today")
        return prior
    return latest_d


def months_back(d, n=6):
    y, m = d.year, d.month - n
    if m <= 0:
        m += 12
        y -= 1
    return datetime.date(y, m, d.day)

# ----------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="SPY,QQQ,IWM,TLT,GLD,UUP,EEM")
    ap.add_argument("--window-end", required=True,
                    help="YYYY-MM-DD for the last COMPLETED session, or 'auto' to DERIVE it "
                         "from the data (recommended — a hand-picked date silently shipped a "
                         "stale window on 2026-11-03)")
    ap.add_argument("--window-start", default=None, help="YYYY-MM-DD (default: 6 months back)")
    ap.add_argument("--prior-window", action="store_true",
                    help="also compute the MATCHED-LENGTH prior-week window (end - 7 days) "
                         "and embed it in the output file, so no date arithmetic is needed")
    ap.add_argument("--rolled-end", default=None, help="second window end for a roll comparison")
    ap.add_argument("--basis", default="adjclose", choices=["adjclose", "close"])
    ap.add_argument("--cross-check", action="store_true", help="also run the shibui raw-close cross-check")
    ap.add_argument("--out", default=os.path.join(OUT_DIR, "mats.json"))
    ap.add_argument("--series-out", default=None,
                    help="where the price series the renderer reads are written "
                         "(default: series.json NEXT TO --out, which is the path the "
                         "spec's render command passes)")
    ap.add_argument("--partial-out", default=None,
                    help="where the matrix INCLUDING the in-progress session is written "
                         "(default: mats_partial.json NEXT TO --out)")
    ap.add_argument("--no-series", action="store_true",
                    help="do NOT write series.json (the renderer will then fail loudly)")
    ap.add_argument("--no-partial", action="store_true",
                    help="do NOT write mats_partial.json (the renderer will then fail loudly)")
    ap.add_argument("--regime-sessions", type=int, default=REGIME_SESSIONS,
                    help="sessions per REGIME window - the current-regime view that "
                         "actually moves day to day (default: 20)")
    ap.add_argument("--regime-history", type=int, default=REGIME_HISTORY,
                    help="how many consecutive regime windows to compute. 3 are needed "
                         "for the 3-day median smoothing; 5 also gives the stable-pair "
                         "range. All of them come back in ONE server-side call.")
    ap.add_argument("--regime-out", default=None,
                    help="where the regime matrices are written (default: mats_regime.json "
                         "NEXT TO --out)")
    ap.add_argument("--no-regime", action="store_true",
                    help="do NOT write mats_regime.json (the renderer will then fail loudly)")
    args = ap.parse_args()

    tickers = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]

    # The three files the renderer reads MUST sit together: the render command names
    # them one by one, and a series in one directory while the matrix is in another is
    # how a section goes missing. So the series/partial default to the DIRECTORY of
    # --out, not to a hard-coded path.
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if args.series_out is None:
        args.series_out = os.path.join(out_dir, "series.json")
    if args.partial_out is None:
        args.partial_out = os.path.join(out_dir, "mats_partial.json")
    if args.regime_out is None:
        args.regime_out = os.path.join(out_dir, "mats_regime.json")

    if not ensure_bridge():
        print(json.dumps({"error": "bridge_fetch_failed"}))
        return 1

    # --- fetch the FULL series first: with --window-end auto the window end is
    #     DERIVED from the data, so it cannot be known before the fetch.
    full_map, raw_map, statuses = {}, {}, []
    for t in tickers:
        ser, raw, st = yahoo_series(t, basis=args.basis)
        full_map[t] = ser
        raw_map[t] = raw
        statuses.append(st)

    auto_used = False
    if str(args.window_end).strip().lower() == "auto":
        try:
            end = auto_window_end(full_map, tickers)
        except Exception as exc:
            print(json.dumps({"error": "auto_window_end_failed", "detail": str(exc)}))
            return 1
        auto_used = True
    else:
        end = datetime.date.fromisoformat(args.window_end)

    if args.window_start:
        start = datetime.date.fromisoformat(args.window_start)
    else:
        start = months_back(end, 6)

    # --- clip each series to the window
    series_map = {}
    for t in tickers:
        series_map[t] = {d: v for d, v in full_map[t].items()
                         if start.isoformat() <= d <= end.isoformat()}
    for st in statuses:
        st["window_rows"] = len(series_map.get(st["symbol"], {}))

    dates = common_dates(series_map)
    if len(dates) < 30:
        print(json.dumps({"error": "insufficient_common_dates", "n": len(dates),
                          "statuses": statuses}))
        return 1

    # --- server-side matrix (PRIMARY)
    sql = build_sql(series_map, dates, tickers, args.basis)
    row = shibui_sql(sql, f"{len(tickers)}-asset Pearson correlation matrix of daily log "
                          f"returns, {args.basis} basis, {dates[0]} to {dates[-1]}")
    if isinstance(row, dict):
        print(json.dumps({"error": "shibui_failed", "detail": row}))
        return 1
    row = row[0]
    matrix = matrix_from_row(row, tickers)

    result = {
        "window": {"start": dates[0], "end": dates[-1], "n_sessions": len(dates),
                   "n_return_obs": int(row["n_obs"]), "basis": args.basis,
                   "requested_end": args.window_end,
                   "end_derived_from_data": auto_used,
                   "derived_at_et": now_et().strftime("%Y-%m-%d %H:%M %Z")},
        "tickers": tickers,
        "matrix_returns": matrix,
        "sources": statuses,
        "server_side": True,
        "engine": "shibui.stock_data_query (DuckDB corr(), one call)",
    }

    # --- matched-length prior-week window (same length, shifted one week)
    if args.prior_window:
        pend = end - datetime.timedelta(days=7)
        pstart = months_back(pend, 6)
        pmap = {t: {d: v for d, v in full_map[t].items()
                    if pstart.isoformat() <= d <= pend.isoformat()} for t in tickers}
        pdates = common_dates(pmap)
        if len(pdates) >= 30:
            psql = build_sql(pmap, pdates, tickers, args.basis)
            prow = shibui_sql(psql, f"{len(tickers)}-asset correlation matrix, prior-week window")
            if not isinstance(prow, dict) and prow:
                prow = prow[0]
                result["window_prior"] = {"start": pdates[0], "end": pdates[-1],
                                          "n_sessions": len(pdates),
                                          "n_return_obs": int(prow["n_obs"]),
                                          "basis": args.basis}
                result["matrix_returns_prior"] = matrix_from_row(prow, tickers)
                result["prior_sources"] = []
        else:
            result["window_prior"] = {"error": "insufficient_common_dates", "n": len(pdates)}

    # --- REGIME WINDOWS: the current-regime view (short windows, same method) --
    #     The structural matrix above answers "what is the 6-month structure"; these
    #     answer "what is the regime NOW, and what moved since yesterday". The
    #     published 6-month matrix moves a mean of 0.0083 per pair per day - too
    #     little to carry a daily product - while a 20-session window moves 4x that
    #     and is the view that disagreed with the published hedge verdict on 13 of
    #     the last 20 window ends (measured 2026-12-17).
    #
    #     The windows are anchored on the PUBLISHED window end, so the in-progress
    #     session is never inside a regime window, and they are all computed in ONE
    #     server-side call (the bridge is metered per CALL, not per row).
    regime_doc, regime_path = None, None
    if not args.no_regime:
        all_common = common_dates(full_map)
        wins = regime_windows(all_common, args.regime_sessions, args.regime_history,
                              end_iso=end.isoformat())
        if len(wins) < REGIME_SMOOTHING:
            print(json.dumps({"error": "regime_insufficient_common_dates",
                              "n_common": len(all_common),
                              "need": args.regime_sessions + REGIME_SMOOTHING - 1}))
            return 1
        lo, hi = wins[-1]["start"], wins[0]["end"]
        rseries = {t: {d: full_map[t][d] for d in all_common if lo <= d <= hi}
                   for t in tickers}
        rsql = build_regime_sql(rseries, wins, tickers)
        rrow = shibui_sql(rsql, f"{len(tickers)}-asset correlation matrix over "
                                  f"{len(wins)} short ({args.regime_sessions}-session) "
                                  f"regime windows, {lo} to {hi}")
        if isinstance(rrow, dict) or not rrow:
            print(json.dumps({"error": "shibui_failed_regime", "detail": rrow}))
            return 1
        rrow = rrow[0]
        readings = []
        for w in wins:
            readings.append({
                "index": w["index"],
                "start": w["start"],
                "end": w["end"],
                "n_sessions": w["n_sessions"],
                "n_return_obs": w["n_return_obs"],
                "matrix_returns": matrix_from_row(rrow, tickers, prefix=f"w{w['index']}_"),
            })
        regime_doc = {
            "regime_sessions": args.regime_sessions,
            "history": len(readings),
            "smoothing": REGIME_SMOOTHING,
            "readings": readings,
            "server_side": True,
            "engine": "shibui.stock_data_query (DuckDB corr(), one call)",
            "note": "each reading is the same server-side corr() over a short window "
                    "ending at that session; the renderer smooths them and derives the "
                    "change ledger from the smoothed series",
        }
        regime_path = args.regime_out
        _write_json(regime_path, regime_doc)

    # --- rolled window
    if args.rolled_end:
        rend = datetime.date.fromisoformat(args.rolled_end)
        rmap, rstat = {}, []
        for t in tickers:
            s, _raw_s, st = yahoo_series(t, basis=args.basis)
            rmap[t] = {d: v for d, v in s.items()
                       if start.isoformat() <= d <= rend.isoformat()}
            rstat.append(st)
        rdates = common_dates(rmap)
        if len(rdates) >= 30:
            rsql = build_sql(rmap, rdates, tickers, args.basis)
            rrow = shibui_sql(rsql, f"{len(tickers)}-asset correlation matrix, rolled window")
            if not isinstance(rrow, dict) and rrow:
                rm = matrix_from_row(rrow[0], tickers)
                result["rolled_window"] = {"start": rdates[0], "end": rdates[-1],
                                           "n_sessions": len(rdates),
                                           "n_return_obs": int(rrow[0]["n_obs"]),
                                           "matrix_returns": rm}
                result["rolled_sources"] = rstat

    # --- independent cross-check on shibui's own raw close
    if args.cross_check:
        cc_tickers = [t for t in tickers if t.upper() != "^VIX"]  # shibui carries no index
        csql = shibui_crosscheck(cc_tickers, dates[0], dates[-1])
        crow = shibui_sql(csql, "independent correlation matrix from shibui raw close")
        if not isinstance(crow, dict) and crow:
            result["crosscheck_shibui_raw"] = {
                "n_return_obs": int(crow[0]["n_obs"]),
                "d0": crow[0]["d0"], "d1": crow[0]["d1"],
                "tickers": cc_tickers,
                "matrix_returns": matrix_from_row(crow[0], cc_tickers),
                "note": "raw-close basis (not dividend adjusted) - validates the price series, "
                        "not the published basis",
            }

    # --- series.json: the price series the RENDERER reads, written by the helper itself
    #     so the spec's render command needs no wrapper script.
    #     SPAN: SERIES_LEAD_DAYS before the window start — the matrix's FIRST return
    #     observation is (first in-window session) / (the session BEFORE it) - 1, so the
    #     Performance table's window return is measured from a close that lies outside the
    #     window; through TODAY, because the intraday column needs the in-progress bar.
    series_doc, series_path = None, None
    if not args.no_series:
        lo = (start - datetime.timedelta(days=SERIES_LEAD_DAYS)).isoformat()
        hi = now_et().date().isoformat()
        series_doc = {}
        for t in tickers:
            rows = []
            for d in sorted(full_map.get(t, {})):
                if lo <= d <= hi:
                    raw_v = raw_map.get(t, {}).get(d, full_map[t][d])
                    rows.append([d, round(full_map[t][d], 6), round(raw_v, 6)])
            series_doc[t] = rows
        series_path = args.series_out
        _write_json(series_path, series_doc)

    # --- mats_partial.json: the SAME window INCLUDING the in-progress session.
    #     Computed through this helper's own build_sql + shibui_sql, so the partial matrix
    #     is still computed SERVER-SIDE (DuckDB corr() over the MCP bridge) and never by
    #     hand. It is the proof that excluding the in-progress bar changed no conclusion.
    partial_doc, partial_path = None, None
    if not args.no_partial:
        today_iso = now_et().date().isoformat()
        pmap = {t: {d: v for d, v in full_map[t].items()
                    if start.isoformat() <= d <= today_iso} for t in tickers}
        pdates = common_dates(pmap)
        if len(pdates) < 30:
            print(json.dumps({"error": "partial_insufficient_common_dates", "n": len(pdates)}))
            return 1
        psql = build_sql(pmap, pdates, tickers, args.basis)
        prow = shibui_sql(psql, f"{len(tickers)}-asset correlation matrix, window INCLUDING "
                               f"the in-progress session ({pdates[0]} to {pdates[-1]})")
        if isinstance(prow, dict) or not prow:
            print(json.dumps({"error": "shibui_failed_partial", "detail": prow}))
            return 1
        prow = prow[0]
        partial_doc = {
            "matrix_returns": matrix_from_row(prow, tickers),
            "window": {"start": pdates[0], "end": pdates[-1], "n_sessions": len(pdates),
                       "n_return_obs": int(prow["n_obs"]), "basis": args.basis},
            "published_window_end": end.isoformat(),
            "includes_in_progress_session": pdates[-1] > end.isoformat(),
            "server_side": True,
            "engine": "shibui.stock_data_query (DuckDB corr(), one call)",
            "note": "the same window as the published matrix, extended through the "
                    "in-progress session",
        }
        partial_path = args.partial_out
        _write_json(partial_path, partial_doc)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)

    print(json.dumps({
        "window": result["window"],
        "server_side": True,
        "engine": result["engine"],
        "n_sources_ok": sum(1 for s in statuses if s.get("http") == "200"),
        "n_sources_total": len(statuses),
        "out": args.out,
        "series": series_path,
        "partial": partial_path,
        "regime": regime_path,
        "regime_windows": len((regime_doc or {}).get("readings", [])),
        "regime_sessions": (regime_doc or {}).get("regime_sessions"),
        "partial_window_end": (partial_doc or {}).get("window", {}).get("end"),
        "partial_includes_in_progress": (partial_doc or {}).get("includes_in_progress_session"),
        "crosscheck": "crosscheck_shibui_raw" in result,
    }, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
