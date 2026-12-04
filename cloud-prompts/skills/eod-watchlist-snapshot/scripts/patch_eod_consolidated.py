#!/usr/bin/env python3
"""Make the session bar and the venue close the EXCHANGE's consolidated record.

EOD_CONSOLIDATED_V1

The venue's /info settled print and Nasdaq's own consolidated historical table disagree on
thin names (INV: 0.2636 vs 0.275 on 2026-12-03). The consolidated table is the exchange's
official closing-price record, so it wins:

  - the history's session bar (open/high/low/close/volume) is replaced by the consolidated row;
  - the venue record's close is replaced by the consolidated close;
  - a symbol with NO vendor session bar GAINS one from the consolidated record.

Symbols with no consolidated record keep everything as published. The result is that ONE
row carries ONE price: the venue close and the bar close are identical, so the base
assembly's venue_vs_bar_diff counter must read 0.

USAGE
-----
python3 patch_eod_consolidated.py --consolidated nasdaq_hist.json --venue venue_info.json \
    --history history_patched.jsonl --session 2026-12-03
"""
from __future__ import annotations

import argparse
import json
import time

MARKER = "EOD_CONSOLIDATED_V1"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--consolidated", required=True)
    ap.add_argument("--venue", required=True)
    ap.add_argument("--history", required=True)
    ap.add_argument("--session", required=True)
    args = ap.parse_args()

    S = args.session
    hist = json.load(open(args.consolidated))
    stats = {"bar_patched": 0, "bar_added": 0, "venue_patched": 0, "no_record": 0}

    venue = json.load(open(args.venue))
    for t, rec in hist.items():
        v = venue.get(t)
        if v is None:
            venue[t] = {"close": rec["close"], "volume": rec.get("volume"),
                        "open": rec.get("open"), "high": rec.get("high"),
                        "low": rec.get("low"),
                        "session_stamp": f"Closed at {S} 4:00 PM ET",
                        "source": "nasdaq_consolidated_historical"}
            stats["venue_patched"] += 1
            continue
        if v.get("close") != rec["close"]:
            stats["venue_patched"] += 1
        v["close"] = rec["close"]
        if rec.get("volume") is not None:
            v["volume"] = rec["volume"]
        for k in ("open", "high", "low"):
            if rec.get(k) is not None:
                v[k] = rec[k]
        v["source"] = "nasdaq_consolidated_historical"
    json.dump(venue, open(args.venue, "w"))

    out = []
    with open(args.history) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            r = hist.get(rec.get("ticker", ""))
            if not r:
                stats["no_record"] += 1
                out.append(line)
                continue
            bars = rec.get("bars") or []
            idx = None
            for i, b in enumerate(bars):
                if len(b) >= 6 and time.strftime("%Y-%m-%d", time.gmtime(int(b[0]))) == S:
                    idx = i
                    break
            if idx is None:
                ts = int(time.mktime(time.strptime(S, "%Y-%m-%d"))) - 4 * 3600
                rec["bars"] = bars + [[ts, r.get("open"), r.get("high"), r.get("low"),
                                       r["close"], r.get("volume")]]
                rec["status"] = "ok"
                stats["bar_added"] += 1
            else:
                b = bars[idx]
                b[1], b[2], b[3], b[4] = r.get("open"), r.get("high"), r.get("low"), r["close"]
                if r.get("volume") is not None:
                    b[5] = r["volume"]
                stats["bar_patched"] += 1
            out.append(json.dumps(rec, separators=(",", ":")))
    with open(args.history, "w") as fh:
        fh.write("\n".join(out) + "\n")
    print("consolidated patch:", stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
