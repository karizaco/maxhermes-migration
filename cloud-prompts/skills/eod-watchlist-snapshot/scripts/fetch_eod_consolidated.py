#!/usr/bin/env python3
"""Pull Nasdaq's CONSOLIDATED historical record for the session - the exchange's own
closing-price and volume table.

EOD_CONSOLIDATED_V1

WHY THIS EXISTS
---------------
The venue's /info secondaryData block is stamped "Closed at <date> 4:00 PM ET" and the
archive has published it as the close of record since 2026-11-12. Measured on the 2026-12-03
session it DISAGREES with the exchange's own consolidated historical table on thin names:
INV published 0.2636 (+417.9%) against the exchange's 0.275 (+440.3%); 3,189 of 4,869 rows
changed their close, 619 of them by more than 0.5% and 11 by more than 5% (AGXI 46.07 ->
36.13, ESLA 0.322 -> 0.355). On all ten of the largest divergences the vendor's daily bar
agreed with the consolidated table and the /info print was the outlier. The consolidated
table is the exchange's OFFICIAL closing-price record, so it is the adjudicator - the same
rule the archive already uses for the prior-session anchor (the 2026-11-23 NVDA repair).

The volume follows the close: the vendor's daily bar understated the consolidated session
volume on 4,268 rows, median +1.78% after the correction (worst -75.5%).

THE ENDPOINT
------------
api.nasdaq.com/api/quote/{SYM}/historical. The date range MUST be wider than the session:
a same-day fromdate=todate range returns NO rows (measured 2026-12-04 - 4,887 calls, 0
hits). A 7-day window works and the session's row is picked out of it.

USAGE
-----
python3 fetch_eod_consolidated.py --symbols symbols.csv --session 2026-12-03 \
    --out nasdaq_hist.json [--workers 16]

OUTPUT
------
{ticker: {close, volume, open, high, low}} - volume is null when the exchange prints "N/A".
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

MARKER = "EOD_CONSOLIDATED_V1"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def num(x):
    s = str(x).replace("$", "").replace(",", "").strip()
    if s in ("", "N/A", "--", "NA"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()

    tickers = [r["ticker"] for r in csv.DictReader(open(args.symbols, newline=""))
               if (r.get("ticker") or "").strip()]
    d = dt.date.fromisoformat(args.session)
    frm = (d - dt.timedelta(days=6)).isoformat()
    to = (d + dt.timedelta(days=1)).isoformat()
    mmdd = args.session[5:].replace("-", "/")

    def work(t):
        url = (f"https://api.nasdaq.com/api/quote/{t}/historical"
               f"?assetclass=stocks&fromdate={frm}&todate={to}&limit=20")
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                           "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=25) as resp:
                    doc = json.loads(resp.read())
                for r in ((doc.get("data") or {}).get("tradesTable") or {}).get("rows") or []:
                    if str(r.get("date", "")).startswith(mmdd):
                        c = num(r.get("close"))
                        if c is None:
                            return t, None
                        v = num(r.get("volume"))
                        return t, {"close": c, "volume": int(v) if v is not None else None,
                                   "open": num(r.get("open")), "high": num(r.get("high")),
                                   "low": num(r.get("low"))}
                return t, None
            except Exception:
                time.sleep(1.0 + attempt)
        return t, None

    out = {}
    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for ticker, rec in pool.map(work, tickers):
            done += 1
            if rec:
                out[ticker] = rec
            if done % 500 == 0:
                print(f"  consolidated {done}/{len(tickers)} ok={len(out)} "
                      f"{time.time()-t0:.0f}s", flush=True)
            time.sleep(0.12)
    json.dump(out, open(args.out, "w"))
    print(f"consolidated: {len(out)}/{len(tickers)} records "
          f"({len(out)/max(len(tickers),1)*100:.1f}%) in {time.time()-t0:.0f}s -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
