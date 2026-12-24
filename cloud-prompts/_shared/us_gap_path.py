#!/usr/bin/env python3
"""us_gap_path.py - the US intraday PATH for cron #15b, and its bell read.

WHAT IT IS
    The morning board (08:00 ET) publishes a US name's PRE-MARKET move. The
    question this answers is what happened to that move: did it survive into the
    open, and how much of it is still standing at the read?

    Every MEASUREMENT comes from the shared helper preopen_feed.py - the prior
    close, the 09:30/09:35/10:00/12:00 marks, the verdict, the give-back and
    the fading-in-progress flag. This file adds exactly ONE thing the helper
    cannot do at a 12:15 ET fire: the 'now' mark.

    WHY THE HELPER CANNOT. preopen_feed.intraday_path() records only FIXED
    marks (09:30, 09:35, 10:00, 12:00, 15:50, 16:00). At a 12:15 ET fire
    neither the 15:50 nor the 16:00 bar exists yet, so the helper's now_pct is
    None and every verdict reads 'unknown'. The last bar at or before the read
    is read out of the SAME 5-minute response the helper already fetches, so
    there is no extra Yahoo traffic.

    THE BELL. The bell bar - the last bar at or before 16:00 ET - is recorded
    too, so a routine that fires AFTER the close can publish the settled
    outcome from the same series instead of pulling it again.

    THE PRE-MARKET COLUMN IS THE MORNING BOARD'S. preopen_feed.build() pulls
    the LIVE scanner's premarket field, which is a DIFFERENT print from the one
    the 08:00 board published (measured 2026-12-22: PEPG 19.41% live against
    17.58% on the board). The board's number is what the reader has, so the
    board's number is what goes in the table - pass --refs, built by
    build_us_refs.py.

USAGE
    python3 us_gap_path.py --date 2026-12-23 --symbols A,B,C \
        --out /workspace/gap_path_raw.json --refs /workspace/us_ref_close.json
"""
import argparse, datetime, json, os, sys, time, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preopen_feed as pf

ET = pf._et()
NOISE_BAND = 2.0          # pf.NOISE_BAND_PCT - a move smaller than this is no gap
BELL_ET = "16:00"

_now_iso = None
_TARGET_DATE = None      # the date the path is measured FOR (not the run date)
_scan_cache = {}
# The ORIGINAL scanner, captured BEFORE the memo wrapper replaces it -
# otherwise the wrapper calls itself (2026-12-23: RecursionError on the first run).
_ORIG_SCANNER = pf.scanner_premarket


def _memo_scanner(symbols):
    """The helper calls the scanner twice; call it once."""
    key = tuple(symbols)
    if key not in _scan_cache:
        _scan_cache[key] = _ORIG_SCANNER(symbols)
    return _scan_cache[key]


def _retry_get(url, timeout=30):
    """curl-style fetch with a backoff on 429/5xx.

    Yahoo rate-limits per egress; a 429 here is transient, not a missing
    symbol, so it is retried before a name is called failed.
    """
    delay = 2.0
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=pf.UA)
            return urllib.request.urlopen(req, timeout=timeout).read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(delay); delay *= 2; continue
            raise
        except Exception as exc:
            last = exc
            if attempt < 3:
                time.sleep(delay); delay *= 2; continue
            raise
    raise last


def _install_capture():
    """Wrap preopen_feed._get so the last bar at or before the read, and the
    bell bar, are captured out of the response the helper already fetches."""
    pf._get = _retry_get

    def _get(url, timeout=30):
        body = _retry_get(url, timeout=timeout)
        if "interval=5m" in url and "/chart/" in url:
            sym = url.split("/chart/")[1].split("?")[0]
            try:
                res = json.loads(body)["chart"]["result"][0]
                ts = res.get("timestamp") or []
                q = res["indicators"]["quote"][0]
                bars = []
                for i, t in enumerate(ts):
                    lt = datetime.datetime.fromtimestamp(t, ET)
                    if lt.date() != _TARGET_DATE:
                        continue
                    if lt.hour < 9 or lt.hour > 16:
                        continue
                    o = q["open"][i]
                    if not o:
                        continue
                    bars.append((lt, o))
                bars.sort(key=lambda x: x[0])
                # The cutoff: the READ TIME for today, and the 16:00 BELL for a
                # PAST date - so a re-read of a finished session publishes that
                # session's close instead of an empty "now".
                last = bell = close = None
                for lt, o in bars:
                    if lt <= _cutoff():
                        last = (lt, o)
                    if lt.hour < 16 or (lt.hour == 16 and lt.minute == 0):
                        bell = (lt, o)
                    if lt.hour == 16 and lt.minute == 0:
                        close = (lt, o)
                _SCAN_CACHE[sym] = {
                    "now_bar_et": last[0].strftime("%H:%M") if last else None,
                    "now_px": round(last[1], 4) if last else None,
                    "bell_bar_et": bell[0].strftime("%H:%M") if bell else None,
                    "bell_px": round(bell[1], 4) if bell else None,
                    "close_bar_et": close[0].strftime("%H:%M") if close else None,
                }
            except Exception as exc:
                _SCAN_CACHE[sym] = {"error": str(exc)[:120]}
        return body

    pf._get = _get


_SCAN_CACHE = {}


def _cutoff():
    """The last moment the "now" mark may be: the read time for TODAY, and the
    16:00 bell for a PAST date - so a re-read of a finished session publishes
    that session's close rather than nothing."""
    bell = datetime.datetime.combine(_TARGET_DATE, datetime.time(16, 0), tzinfo=ET)
    return min(_now_iso, bell)


def _pct(px, prior):
    if px is None or not prior:
        return None
    return round((px / prior - 1) * 100, 2)


def _given_back(start_pct, end_pct):
    """How much of the opening move is gone, in %. A reversed gap is 100%."""
    if start_pct is None or end_pct is None or start_pct == 0:
        return None
    if start_pct * end_pct < 0:
        return 100.0
    if abs(end_pct) >= abs(start_pct):
        return 0.0
    return round((abs(start_pct) - abs(end_pct)) / abs(start_pct) * 100.0, 1)


def main():
    global _now_iso
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--symbols", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--refs", default="")
    args = ap.parse_args()

    global _TARGET_DATE
    _now_iso = datetime.datetime.now(ET)
    _TARGET_DATE = datetime.date.fromisoformat(args.date)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    refs = {}
    if args.refs and os.path.exists(args.refs):
        refs = json.load(open(args.refs, encoding="utf-8"))

    _install_capture()
    pf.scanner_premarket = _memo_scanner
    res = pf.build(symbols, args.date, want_feed=False)

    rows = []
    for r in res["rows"]:
        sym = r.get("ticker")
        m = _SCAN_CACHE.get(sym) or {}
        prior = r.get("prior_close")
        now_pct = _pct(m.get("now_px"), prior)
        bell_pct = _pct(m.get("bell_px"), prior)
        open_pct = r.get("open_0930_pct")
        if open_pct is None:
            open_pct = r.get("open_0935_pct")
        # THE BOARD'S pre-market print, not the live scanner's.
        pm = (refs.get(sym) or {}).get("premarket_pct")
        if pm is None:
            pm = r.get("premarket_pct")
        gb = pf.gap_given_back_pct(open_pct, now_pct)
        rows.append({
            "ticker": sym,
            "name": r.get("name"),
            "error": r.get("error"),
            "prior_close": prior,
            "premarket_pct": pm,
            "premarket_source": "morning_board" if pm is not None and sym in refs else "live_scanner",
            "open_0930": open_pct,
            "at_0935": r.get("open_0935_pct"),
            "at_1000": r.get("at_1000_pct"),
            "at_1200": r.get("at_1200_pct"),
            "now": now_pct,
            "now_bar_et": m.get("now_bar_et"),
            "bell": bell_pct,
            "bell_bar_et": m.get("bell_bar_et"),
            "close_bar_et": m.get("close_bar_et"),
            "give_back": None if gb is None else round(gb, 1),
            "pm_to_open_given_back": _given_back(pm, open_pct),
            "verdict": pf.verdict(open_pct, now_pct),
            "fading": pf.fading_in_progress(gb),
            "real_gap": open_pct is not None and abs(open_pct) >= NOISE_BAND,
        })

    out = {
        "date": args.date,
        "read_et": _now_iso.isoformat(),
        "noise_band": NOISE_BAND,
        "bell_et": BELL_ET,
        "bell_state": "printed" if any(x.get("close_bar_et") == "16:00" for x in rows) else "not_printed",
        "symbols": len(symbols),
        "rows": rows,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    measured = sum(1 for x in rows if not x.get("error"))
    failed = [x["ticker"] for x in rows if x.get("error")]
    print(f"us_gap_path: {measured}/{len(rows)} measured -> {args.out}")
    if failed:
        print(f"us_gap_path: FAILED {len(failed)}: {', '.join(failed)}")
    print(f"us_gap_path: bell {out['bell_state']} (last bar at or before {BELL_ET} ET)")


if __name__ == "__main__":
    main()
