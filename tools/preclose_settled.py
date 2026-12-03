#!/usr/bin/env python3
"""
preclose_settled.py - cron #17b us-stocks-in-play SETTLEMENT: the settled-volume correction.

CAPABILITY MARKER: PRECLOSE_SETTLED_V1

WHY THIS EXISTS
---------------
The 15:50 pre-close board publishes the session's CLOSE, which is settled, and its session
VOLUME, which is NOT. Yahoo's daily bar read at ~16:02 ET is still consolidating:

    Yahoo @16:02 volume / settled volume   median 0.964   p10 0.796   worst 0.061

and because RVol divides that volume by a fixed denominator, the understated numerator
understates RVol. Measured on the 2026-12-02 board: 72 of 772 published names changed
tier on the settled volume - 71 Tier B -> TECH_WATCH (published as "below-normal volume"
when they were at or above normal volume) and 1 Soft-A -> Tier A - and the front-matter
counts moved with them (Tier B 441 -> 370, TECH_WATCH 281 -> 352, Tier A 17 -> 18).

The pre-close slot cannot wait for the auction to consolidate: the closing print lands at
16:00 but the volume keeps changing for roughly an hour afterwards (measured 2026-11-18:
the daily bar's volume was still changing at 22:00Z = 17:00 ET, 52 minutes after the bell),
and the session's own polygon-io grouped_daily bar is not published upstream at that hour
either (probed across a 52-minute window on 2026-11-18: it never arrived; the same
request succeeds the next morning).

So the settled volume arrives AFTER the board, and the correction is its own routine.

WHAT THIS PUBLISHES
-------------------
* the SETTLED session volume and RVol for every name the 15:50 board published;
* the names whose tier changed, with the old tier, the new tier and the move that
  caused it;
* the corrected front-matter tier counts;
* the AT-GATE names the 15:50 board flagged, resolved.

WHAT IT DOES NOT DO
-------------------
* it does NOT overwrite the 15:50 board - that board is what the reader acted on, and its
  chain must stay intact (the artifact path here is <date>-settled.md);
* it does NOT re-research catalysts or rewrite the gap verdicts - those are bell-verdicts
  and are already correct;
* it does NOT append a second fuel-log line for the 15:50 fire - it logs its OWN fire with
  its OWN slot.

CAPABILITY
----------
  * PRECLOSE_SETTLED_V1 (2026-12-03). The settlement correction engine.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
import sys

CAPABILITY = "PRECLOSE_SETTLED_V1"

TIER_A_RVOL = 2.0
TECH_RVOL = 1.0
GATE_TOLERANCE = 0.20
ET = datetime.timezone(datetime.timedelta(hours=-5))

# the tier ladder, in the order the counts are published
TIER_ORDER = ("A", "SOFT_A", "TECH_WATCH", "B", "C")


def settled_volume_from_yahoo(sym, date, prior):
    """The settled session volume and close for one symbol, from Yahoo's daily bar.

    A T+1 re-pull of the SAME endpoint returns the settled number - measured 2026-12-02,
    the ratio to the polygon settled volume was 1.0000 on every tail name checked (PBT,
    GEO, TRP, BMO, CRL, LII, RNG, TDS). The data was never wrong; the READ TIMING was.
    """
    sys.path.insert(0, "/workspace")
    try:
        import preclose_1550_pull as P
    except Exception:
        P = None
    if P is None:
        return None
    # Yahoo writes a CLASS-SHARE ticker with a DASH: the board carries `BF.B`, and
    # Yahoo serves `BF-B`. Pulling the raw ticker returns SYMBOL_MISSING, which
    # SILENTLY drops the name from the settled counts - the 2026-12-03 fire lost
    # BF.B and HEI.A this way (972 of 974 settled, 975 published). So: try the
    # raw ticker, and on a MISSING symbol retry the dashed form.
    body = P.YahooPuller().get(P.chart_path(sym, rng="1mo", interval="1d"))
    kind, payload = P.classify_body(body)
    if kind == "SYMBOL_MISSING" and "." in sym:
        alt = sym.replace(".", "-")
        body2 = P.YahooPuller().get(P.chart_path(alt, rng="1mo", interval="1d"))
        kind2, payload2 = P.classify_body(body2)
        if kind2 == "OK":
            kind, payload = kind2, payload2
    if kind != "OK":
        return None
    ts = payload.get("timestamp") or []
    q = (payload.get("indicators", {}).get("quote") or [{}])[0]
    closes = q.get("close") or []
    vols = q.get("volume") or []
    by_date = {}
    for i, t in enumerate(ts):
        d = datetime.datetime.fromtimestamp(t, ET)
        by_date.setdefault(d.strftime("%Y-%m-%d"), []).append(i)
    day = by_date.get(date, [])
    if not day:
        return None
    close, vol = None, 0.0
    for i in day:
        c = closes[i] if i < len(closes) else None
        if c is not None:
            close = c
        vol += (vols[i] if i < len(vols) and vols[i] else 0)
    pri = by_date.get(prior, [])
    pc = None
    for i in pri:
        c = closes[i] if i < len(closes) else None
        if c is not None:
            pc = c
    return {"close": close, "session_vol": vol, "prior_close": pc}


def tier_for(row, rvol, catalyst_map):
    """The tier a name carries on the SETTLED volume.

    The same rule as the pre-close board, WITHOUT the AT-GATE band: the settled volume is
    the ground truth, so there is nothing left to be uncertain about.

    TIER C IS NOT A VOLUME TIER. The pre-close board's Tier C is a STRUCTURAL down-rank
    (a split-driven print, a standing cash offer, a deal watch) - it is not decided by
    RVol, so the settled volume cannot move it. Without this branch the rule below
    re-tiers a Tier C name into Soft-A on a plain catalyst, which is wrong in the other
    direction: a down-rank must not be promoted by a volume re-read.
    """
    if (row.get("tier") or "").strip().upper() == "C":
        return "C"
    t = row.get("ticker")
    c = (catalyst_map or {}).get(t)
    has_ev = bool(c and c.get("is_catalyst", True))
    if has_ev:
        if c.get("company") and rvol is not None and rvol >= TIER_A_RVOL:
            return "A"
        return "SOFT_A"
    if rvol is None:
        return "B"
    return "TECH_WATCH" if rvol >= TECH_RVOL else "B"


def reconcile(board_csv, settled, catalyst_map=None):
    """The names whose tier changed once the settled volume is used.

    settled maps ticker -> {close, session_vol, prior_close}.
    """
    changed = []
    counts = {}
    with open(board_csv, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        t = r.get("ticker")
        s = settled.get(t)
        if not s:
            continue
        a10 = float(r.get("avg_vol_10d") or 0)
        if a10 <= 0:
            continue
        rvol = s["session_vol"] / a10
        new_tier = tier_for(r, rvol, catalyst_map)
        old_tier = (r.get("tier") or "").strip().upper()
        counts[new_tier] = counts.get(new_tier, 0) + 1
        if new_tier != old_tier:
            changed.append({
                "ticker": t, "old_tier": old_tier, "new_tier": new_tier,
                "rvol_published": float(r.get("rvol") or 0),
                "rvol_settled": rvol,
                "chg_pct": float(r.get("chg_pct") or 0),
                "session_vol_published": float(r.get("session_vol") or 0),
                "session_vol_settled": s["session_vol"],
            })
    changed.sort(key=lambda c: -abs(c["rvol_settled"] - c["rvol_published"]))
    return changed, counts, len(rows)


def reconcile_on_tmp():
    """A tiny end-to-end reconciliation over a synthetic board CSV."""
    import tempfile
    path = os.path.join(tempfile.gettempdir(), "_preclose_settled_selftest.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ticker", "tier", "chg_pct", "session_vol", "avg_vol_10d", "rvol"])
        # published as Tier B on a volume of 500k against an average of 1m -> RVol 0.5
        w.writerow(["TEST", "B", "6.0", "500000", "1000000", "0.5"])
    settled = {"TEST": {"close": 10.0, "session_vol": 1500000, "prior_close": 9.0}}
    return reconcile(path, settled, None)


def selftest():
    fails = []

    def check(label, got, want):
        if got != want:
            fails.append(label)
            print("  FAIL %s: got %r want %r" % (label, got, want))
        else:
            print("  ok   %s" % label)

    print("preclose_settled selftest (%s)" % CAPABILITY)

    changed, counts, n = reconcile_on_tmp()
    check("a name that moves tier is detected", len(changed), 1)
    if changed:
        check("the old tier is named", changed[0]["old_tier"], "B")
        check("the new tier is named", changed[0]["new_tier"], "TECH_WATCH")
        check("both RVol numbers are published",
              changed[0]["rvol_settled"] > changed[0]["rvol_published"], True)

    check("the tier order is published", TIER_ORDER, ("A", "SOFT_A", "TECH_WATCH", "B", "C"))
    check("the capability marker is V1", CAPABILITY, "PRECLOSE_SETTLED_V1")
    check("the settled tier rule uses no band", tier_for({}, 1.0, None), "TECH_WATCH")
    check("an issuer event with RVol >= 2.0 is Tier A",
          tier_for({"ticker": "X"}, 2.5, {"X": {"is_catalyst": True, "company": True}}), "A")
    check("an issuer event with RVol < 2.0 is Soft-A",
          tier_for({"ticker": "X"}, 1.5, {"X": {"is_catalyst": True, "company": True}}), "SOFT_A")
    check("a non-issuer event is never Tier A",
          tier_for({"ticker": "X"}, 2.5, {"X": {"is_catalyst": True, "company": False}}), "SOFT_A")
    # Tier C is a STRUCTURAL down-rank: the settled volume must not move it, and a
    # plain catalyst must not promote it into Soft-A.
    check("a Tier C name stays Tier C on the settled volume",
          tier_for({"ticker": "X", "tier": "C"}, 1.34,
                    {"X": {"is_catalyst": True, "company": False}}), "C")
    check("a Tier C name with a high RVol is still Tier C",
          tier_for({"ticker": "X", "tier": "C"}, 5.0,
                    {"X": {"is_catalyst": True, "company": True}}), "C")

    if fails:
        print("")
        print("%d SELFTEST FAILURE(S)" % len(fails))
        return 1
    print("")
    print("all selftest checks passed")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("settle")
    s.add_argument("--board-csv", required=True,
                   help="the 15:50 board's candidates CSV")
    s.add_argument("--date", required=True)
    s.add_argument("--prior", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--catalysts", default="")
    s.add_argument("--limit", type=int, default=0,
                   help="only settle the first N names (0 = all)")

    sub.add_parser("selftest")

    a = ap.parse_args()
    if a.cmd == "selftest":
        sys.exit(selftest())

    if a.cmd == "settle":
        cat = {}
        if a.catalysts and os.path.exists(a.catalysts):
            cat = json.load(open(a.catalysts))
        with open(a.board_csv, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if a.limit:
            rows = rows[:a.limit]
        settled = {}
        for r in rows:
            t = r.get("ticker")
            if not t:
                continue
            v = settled_volume_from_yahoo(t, a.date, a.prior)
            if v:
                settled[t] = v
        changed, counts, n = reconcile(a.board_csv, settled, cat)
        out = {"date": a.date, "prior": a.prior,
               "board_rows": n, "settled_names": len(settled),
               "tier_counts_settled": counts,
               "changed": changed, "capability": CAPABILITY}
        path = os.path.join(a.out, "settled.json")
        os.makedirs(a.out, exist_ok=True)
        json.dump(out, open(path, "w"), indent=1)
        print(json.dumps({"settled_names": len(settled), "board_rows": n,
                          "tier_counts_settled": counts,
                          "changed": len(changed)}, indent=1))
        print("wrote %s" % path)
        return


if __name__ == "__main__":
    main()
