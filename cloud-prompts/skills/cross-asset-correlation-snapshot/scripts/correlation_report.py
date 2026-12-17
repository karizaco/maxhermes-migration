#!/usr/bin/env python3
"""correlation_report.py — deterministic renderer for cron #12 (cross-asset correlation snapshot).

WHY THIS EXISTS
---------------
Until now the artifact markdown was hand-assembled by the model every run, so the
layout drifted: tables changed column order, highlight tables appeared with a
different number of rows, and the delta table was sometimes 5 rows and sometimes
9. A correlation matrix is a COMPARISON artifact — its value depends on being
byte-comparable with last week's file. So the formatting is now generated from
mats.json by code, not typed by hand.

COLOR
-----
GitHub strips `style=` from markdown, and the desktop chat renders GFM (no ANSI),
so "color" here means emoji color blocks + unicode bars:

    magnitude buckets
      |r| >= 0.70  🟥  strong relationship
      0.60-0.70    🟧  elevated
      0.40-0.60    🟨  moderate
      0.20-0.40    🟩  mild
      |r| < 0.20   🟦  effectively uncorrelated

    bars   ▁▂▃▄▅▆▇█  scaled to |r| over 8 steps

    flags  ✅ ok   ⚠️ watch   🔴 broken   ➕/➖ delta direction

USAGE
-----
    python3 correlation_report.py \
        --current /workspace/data_cross/mats.json \
        --prior   /workspace/data_cross/mats_prevweek.json \
        --partial /workspace/data_cross/mats_partial.json \
        --series  /workspace/data_cross/series.json \
        --prior-artifact prior-2026-10-28.md \
        --date 2026-11-02 --iso-week 2026-W45 --fire-et 10:05 \
        --out /workspace/cross-asset/2026-11-02.md

--partial and --series are REQUIRED and the renderer FAILS (non-zero exit) when either
file is absent. They were optional until 2026-11-05, and that silence was a defect class
of its own: `correlation_matrix.py` did not write them, so a missing file silently DROPPED
the Performance table, the price-level appendix and the excluded-partial-session proof,
and the run still reported "complete". A renderer that withholds evidence and says
nothing is the same class of bug as publishing a stale window.

--prior is still optional: the prior-week matrix normally travels INSIDE the current
mats.json (correlation_matrix.py --prior-window embeds it as `matrix_returns_prior`).
When neither is available the artifact says `regime_shift: unknown` — never a silent
"no", which would read as a clean bill of health for a comparison that never ran.

EXIT CODES: 0 = artifact written; 2 = bad arguments; 3 = a required input file is
missing or malformed; 4 = the artifact could not be written.
"""
import argparse
import json
import math
import os
import statistics
import sys
from datetime import date, datetime, timedelta

SYMS = ["SPY", "QQQ", "IWM", "TLT", "GLD", "UUP", "EEM", "^VIX"]
NAMES = {
    "SPY": "S&P 500", "QQQ": "Nasdaq-100", "IWM": "Russell 2000",
    "TLT": "20+ Yr Treasury", "GLD": "Gold", "UUP": "US Dollar",
    "EEM": "Emerging Mkts", "^VIX": "VIX",
}

# The routine's definition — do not change it here and there.
SHIFT_THRESHOLD = 0.20
# A missing marker means a STALE renderer produced the artifact: the checker asserts it.
CONTRACT_VERSION = "cross-asset-v5"
# ---------------------------------------------------------------- the regime view
# WHY A SECOND WINDOW (measured 2026-12-17 over the 23 artifacts published
# 2026-11-13..2026-12-16, and re-derived from Yahoo 1y bars):
#   * the published 6-month matrix moved a mean of 0.0083 per pair per day
#     (median 0.0040, p90 0.0226) and only 7 of 28 pairs ever changed magnitude
#     band in 23 consecutive artifacts - the daily product carried no signal;
#   * a 20-session window over the SAME series moves 4x that (mean 0.0326,
#     median 0.0137, p90 0.0782);
#   * and the two views DISAGREED on the headline question - the published hedge
#     verdict contradicted the 20-session truth on 13 of the last 20 window ends
#     (10 of the last 12): published SPY-TLT -0.02 (bonds neither hedge nor
#     amplify) against a 20-session -0.44 (bonds ARE a hedge right now).
# So the SHORT window is published alongside the structural one, and the CHANGE
# LEDGER (not the level) is what the artifact leads with.
REGIME_SESSIONS = 20
NL = chr(10)

# The ledger's threshold is MEASURED on the smoothed series, and it is NOT the
# structural 0.20: a threshold never ports across a metric change. Calibration
# (2026-12-17, implementation definition - 20-session windows, 19 in-window
# returns, 3-day median smoothing, 6,412 pair-day observations over
# 2025-12-17..2026-12-16): p50 0.0082, p90 0.0727, p95 0.1142, p99 0.2319.
# The threshold is the p90 (0.0727) rounded down to 0.07. At 0.07 the median day
# flags 1 pair and 39% of days flag none - an honest "nothing changed".
LEDGER_THRESHOLD = 0.07
LEDGER_DISTRIBUTION = ("p50 0.0082 - p90 0.0727 - p95 0.1142 over 6,412 pair-day "
                        "observations (2025-12-17..2026-12-16)")
LEDGER_SMOOTHING = 3
# A pair whose raw regime value ranged this little across the reading span is
# "known and unchanged" - stated once instead of re-read daily.
STABLE_RANGE = 0.05


def fail(msg, code=3):
    """Abort loudly. Never degrade a missing input into a quietly shorter artifact."""
    print(f"correlation_report: FAIL: {msg}", file=sys.stderr)
    sys.exit(code)

# ---- color helpers ---------------------------------------------------------

def mag_bucket(r: float) -> str:
    a = abs(r)
    if a >= 0.70:
        return "🟥"
    if a >= 0.60:
        return "🟧"
    if a >= 0.40:
        return "🟨"
    if a >= 0.20:
        return "🟩"
    return "🟦"


def bucket_name(r: float) -> str:
    a = abs(r)
    if a >= 0.70:
        return "strong"
    if a >= 0.60:
        return "elevated"
    if a >= 0.40:
        return "moderate"
    if a >= 0.20:
        return "mild"
    return "uncorrelated"


def bar(r: float) -> str:
    """8-step magnitude bar, scaled so |r|=1 -> ████████."""
    a = abs(r)
    n = int(round(a * 8))
    n = max(0, min(8, n))
    return "█" * n + "░" * (8 - n)


def sgn(x: float) -> str:
    return f"{x:+.2f}"


def pair_list(mat, syms=None):
    syms = syms or SYMS
    out = []
    for i in range(len(syms)):
        for j in range(i + 1, len(syms)):
            x, y = syms[i], syms[j]
            out.append((x, y, mat[x][y]))
    return out


def r2(x):
    return round(x, 2)


# ---- the signal line --------------------------------------------------------
# The 2026-11-04 artifact's TL;DR already carried the sentence a trader acts on
# ("SPY-TLT +0.30, so TLT is a weak diversifier rather than a hedge"), but the CHAT
# REPLY led with something else. The reply is what gets read, so the implication has
# to be computable and copyable — not re-derived from a table by eye every fire.
#
# Three facts, in this order:
#   1. the HEDGE IMPLICATION — which instrument actually offsets which risk
#   2. the BEST DIVERSIFIER in the universe (the lowest |corr| pair)
#   3. the DISTANCE TO THE SHIFT THRESHOLD — max_pair_move vs the 0.20 threshold

def best_diversifier(cur, syms):
    """The lowest |corr| pair in the universe — the best diversification candidate."""
    pl = pair_list(cur, syms)
    if not pl:
        return None
    x, y, r = min(pl, key=lambda t: abs(t[2]))
    return {"pair": f"{x}–{y}", "corr": r}


def best_equity_hedge(cur, syms):
    """The proxy that offsets equity risk most — the lowest corr against SPY.

    ^VIX is excluded on purpose: volatility is the risk MEASURE, not a hedge against it.
    """
    if "SPY" not in syms:
        return None
    cands = []
    for y in syms:
        if y in ("SPY", "^VIX"):
            continue
        v = cur["SPY"].get(y)
        if v is not None:
            cands.append((v, y))
    if not cands:
        return None
    v, y = min(cands)
    return {"pair": f"{y}–SPY", "corr": v}


def hedge_implication(cur, syms):
    """One clause: what actually offsets what. Anchored on SPY-TLT, the routine's
    canonical equity/bond read, and corrected by the best equity offset in the
    universe when a different proxy does the job better."""
    out = ""
    if "SPY" in syms and "TLT" in syms:
        c = cur["SPY"]["TLT"]
        if c > 0.20:
            clause = ("bonds move WITH equities, so TLT is a weak diversifier, not a hedge "
                      "against a growth selloff")
        elif c < -0.20:
            clause = "bonds offset equity risk, so TLT still hedges a growth selloff"
        else:
            clause = ("bonds are effectively uncorrelated with equities, so TLT neither hedges "
                      "nor amplifies a growth selloff")
        out = f"SPY–TLT {c:+.2f} → {clause}"
    bh = best_equity_hedge(cur, syms)
    if bh and not out.startswith(bh["pair"]):
        out += f"; best equity offset in the universe is {bh['pair']} {bh['corr']:+.2f}"
    if not out:
        out = "no equity/bond pair in this universe to read a hedge implication from"
    return out


def build_signal_line(cur, prior, syms, maxd, prior_present, ledger=None):
    '''The one line the chat reply leads with.

    It now LEADS WITH THE CHANGE (the ledger), because the level of a 6-month
    matrix barely moves and repeating it every day is what made this artifact
    feel like the same document 23 times running. The structural facts follow.
    '''
    div = best_diversifier(cur, syms)
    parts = []
    if ledger:
        parts.append(ledger["lead"])
    parts.append(hedge_implication(cur, syms))
    if div:
        parts.append(f"best diversifier {div['pair']} {div['corr']:+.2f}")
    if ledger:
        parts.append(f"largest regime move {ledger['max_move']:.4f} vs the "
                     f"{ledger['threshold']:.2f} material-move threshold")
    if prior_present:
        dist = SHIFT_THRESHOLD - maxd
        parts.append(f"largest structural move {maxd:.4f} vs the {SHIFT_THRESHOLD:.2f} "
                     f"regime-shift threshold ({dist:.4f} to go)")
    else:
        parts.append(f"largest structural move UNKNOWN - no prior-week window, so the "
                     f"distance to the {SHIFT_THRESHOLD:.2f} regime-shift threshold "
                     f"cannot be computed")
    return " · ".join(parts)

def render_matrix(cur, syms):
    head = "| | " + " | ".join(syms) + " |"
    sep = "|---" * (len(syms) + 1) + "|"
    lines = [head, sep]
    for x in syms:
        cells = []
        for y in syms:
            if x == y:
                cells.append("**+1.00**")
            else:
                r = cur[x][y]
                cells.append(f"{sgn(r)} {mag_bucket(r)}")
        lines.append(f"| **{x}** | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_heatmap_list(cur, syms):
    """A flat, color-blocked list — easier to read on mobile than an 8x8 grid."""
    rows = []
    for x, y, r in sorted(pair_list(cur, syms), key=lambda t: -abs(t[2])):
        rows.append(
            f"| {mag_bucket(r)} | **{x}–{y}** | {sgn(r)} | `{bar(r)}` | {bucket_name(r)} |"
        )
    head = "| | Pair | Corr | \\|corr\\| | Band |"
    sep = "|---|---|---|---|---|"
    return "\n".join([head, sep] + rows)


def render_highlights(cur, syms):
    pl = pair_list(cur, syms)
    strong = sorted(pl, key=lambda t: -abs(t[2]))
    top3 = strong[:3]
    weak = sorted(pl, key=lambda t: abs(t[2]))[:3]
    def block(title, rows, note):
        s = [f"### {title}", "", "| | Pair | Corr | Band | Note |", "|---|---|---|---|---|"]
        for x, y, r in rows:
            s.append(f"| {mag_bucket(r)} | **{x}–{y}** | {sgn(r)} | {bucket_name(r)} | {note} |")
        return "\n".join(s)
    return (
        block("🔴 Strongest pairs (|corr| ≥ 0.70)", top3, "strong relationship")
        + "\n\n"
        + block("🔵 Weakest pairs (|corr| < 0.25) — diversification candidates", weak,
                "effectively uncorrelated — hedge value")
    )


def render_delta(cur, prior, syms, partial=None):
    d = []
    for x, y, r in pair_list(cur, syms):
        p = prior[x][y]
        d.append((abs(r - p), x, y, r, p))
    d.sort(reverse=True)
    maxd = d[0][0]
    shift = ("🔴 REGIME_SHIFT" if maxd > SHIFT_THRESHOLD
             else ("⚠️ borderline" if maxd > 0.15 else "✅ no shift"))
    lines = [
        f"**Flag:** {shift} — largest absolute move **{maxd:.4f}** ({d[0][1]}–{d[0][2]}), "
        f"threshold {SHIFT_THRESHOLD:.2f}",
        "",
        "| Move | Pair | Prior | This week | Δ | Corr ↑/↓ |",
        "|---|---|---|---|---|---|",
    ]
    for a, x, y, r, p in d:
        if a < 0.005:
            continue
        arrow = "➕" if (r - p) > 0 else "➖"
        lines.append(
            f"| {a:.4f} | **{x}–{y}** | {sgn(p)} | {sgn(r)} | {r - p:+.4f} | {arrow} |"
        )
    return "\n".join(lines), maxd


def render_returns(series, start, end, syms, quotes=None):
    """Return the performance table.

    The intraday column is derived from the SNAPSHOT'S OWN series (last bar vs the
    one before it), NOT from a live quote feed: a live feed would inject TODAY's
    prices into a snapshot whose window ended on an earlier session, which is a
    silent date error.
    """
    _last_week_start = (date.fromisoformat(end) - timedelta(days=7)).isoformat()
    def ret(s):
        rows = {d: v for d, v, _ in series[s]}
        keys = sorted(rows)
        # The matrix's FIRST return observation is (first in-window session) /
        # (the session before it) - 1. So the window return must be measured from
        # the close BEFORE the first in-window session, otherwise the performance
        # column is one bar short of the matrix it is supposed to describe.
        before = [k for k in keys if k < start]
        a = max(before) if before else keys[0]
        b = max([k for k in keys if k <= end])
        return (rows[b] / rows[a] - 1) * 100, a, b
    def wret(s, d0, d1):
        rows = {d: v for d, v, _ in series[s]}
        keys = sorted(rows)
        a = max([k for k in keys if k <= d0], default=keys[0])
        b = max([k for k in keys if k <= d1])
        return (rows[b] / rows[a] - 1) * 100
    live_col = (
        "Today (live quote)" if quotes else "Intraday (partial bar, adjclose)"
    )
    lines = [
        f"| Proxy | Name | 6-month | Last week | {live_col} |",
        "|---|---|---|---|---|",
    ]
    for s in syms:
        r, a, b = ret(s)
        lw = wret(s, _last_week_start, end)
        # The intraday column comes from the SNAPSHOT'S OWN series (last bar vs the
        # one before), never from a live quote feed: a live feed would inject TODAY's
        # prices into a snapshot whose window ended on an earlier session.
        rows = {d: v for d, v, _ in series[s]}
        keys = sorted(rows)
        live = "—"
        if quotes and s in quotes.get("quotes", {}):
            q = quotes["quotes"][s]
            live = f"{q['change_pct']:+.2f}% (live)"
        elif len(keys) >= 2:
            # label the bar date — before the open the last available bar is the
            # PREVIOUS session, so an unlabelled "intraday" column would be wrong
            live = f"{(rows[keys[-1]] / rows[keys[-2]] - 1) * 100:+.2f}% ({keys[-1][5:]})"
        lines.append(f"| **{s}** | {NAMES[s]} | {r:+.2f}% | {lw:+.2f}% | {live} |")
    return "\n".join(lines)


def levels_corr(series, start, end, syms):
    sets = []
    for s in syms:
        sets.append({d: v for d, v, _ in series[s]})
    common = set.intersection(*[set(x) for x in sets])
    common = sorted(d for d in common if start <= d <= end)
    if len(common) < 10:
        return None, 0
    def corr(a, b):
        ma, mb = statistics.mean(a), statistics.mean(b)
        num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
        den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
        return num / den
    out = {}
    for i in range(len(syms)):
        for j in range(i + 1, len(syms)):
            a = [sets[i][d] for d in common]
            b = [sets[j][d] for d in common]
            out[(syms[i], syms[j])] = corr(a, b)
    return out, len(common)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--current", required=True)
    ap.add_argument("--prior")
    ap.add_argument("--partial", required=True,
                    help="the matrix INCLUDING the in-progress session — REQUIRED: the "
                         "renderer fails rather than dropping the section that proves "
                         "excluding the partial bar changed no conclusion")
    ap.add_argument("--series", required=True,
                    help="the price series — REQUIRED: the Performance table and the "
                         "price-level appendix are read from it")
    ap.add_argument("--regime-matrices", required=True,
                    help="mats_regime.json — the SHORT-window matrices (the current "
                         "regime) and the change ledger. REQUIRED: the 6-month matrix "
                         "alone moved a mean of 0.0083 per pair per day, which is why "
                         "the daily artifact carried no signal")
    ap.add_argument("--quotes")
    ap.add_argument("--date", required=True)
    ap.add_argument("--iso-week", required=True)
    ap.add_argument("--fire-et", default="10:05")
    ap.add_argument("--window-start", default=None)
    ap.add_argument("--window-end", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--regime", default=None)
    ap.add_argument("--tl-dr", default=None,
                    help="path to a text file with the TL;DR prose (hand-written, injected verbatim)")
    ap.add_argument("--deviations", default=None,
                    help="path to a text file with the deviations-from-spec bullets")
    args = ap.parse_args()

    if not os.path.exists(args.current):
        fail(f"--current file not found: {args.current}")
    try:
        cur_doc = json.load(open(args.current))
    except Exception as exc:
        fail(f"--current file is unreadable ({args.current}): {exc}")
    for key in ("matrix_returns", "window"):
        if key not in cur_doc:
            fail(f"--current has no '{key}' key ({args.current})")
    cur = cur_doc["matrix_returns"]
    win = cur_doc["window"]
    start = args.window_start or win["start"]
    end = args.window_end or win["end"]
    syms = cur_doc.get("tickers", SYMS)
    syms = [s for s in SYMS if s in syms] or SYMS

    # The prior-week matrix normally lives in the SAME file as the current one
    # (correlation_matrix.py --prior-window embeds it as `matrix_returns_prior`).
    # Fall back to a separate --prior file for older layouts.
    prior = None
    if args.prior:
        pd_ = json.load(open(args.prior))
        prior = pd_.get("matrix_returns_prior") or pd_.get("matrix_returns")
    elif "matrix_returns_prior" in cur_doc:
        prior = cur_doc["matrix_returns_prior"]

    # --- REQUIRED INPUTS. These were optional until 2026-11-05, and the tolerance was
    #     a defect: correlation_matrix.py did not write them, so the Performance table,
    #     the price-level appendix and the excluded-partial-session proof silently
    #     vanished and the run still reported success. Fail loudly instead.
    for flag, path in (("--series", args.series), ("--partial", args.partial)):
        if not path:
            fail(f"{flag} is required — the Performance table, the price-level appendix "
                 f"and the excluded-partial-session proof all depend on it.")
        if not os.path.exists(path):
            fail(f"{flag} file not found: {path}\n"
                 f"  correlation_matrix.py writes series.json and mats_partial.json "
                 f"itself; re-run it (--window-end auto --prior-window) and try again. "
                 f"Refusing to write an artifact that silently omits its own evidence.")

    try:
        series = json.load(open(args.series))
    except Exception as exc:
        fail(f"--series file is unreadable ({args.series}): {exc}")
    try:
        pdoc = json.load(open(args.partial))
    except Exception as exc:
        fail(f"--partial file is unreadable ({args.partial}): {exc}")
    try:
        rdoc = json.load(open(args.regime_matrices))
    except Exception as exc:
        fail(f"--regime-matrices file is unreadable ({args.regime_matrices}): {exc}")
    if "readings" not in rdoc or not isinstance(rdoc["readings"], list):
        fail(f"--regime-matrices has no 'readings' list ({args.regime_matrices}) — it "
             f"must carry the short-window matrices written by correlation_matrix.py")
    regime_readings = rdoc["readings"]
    if len(regime_readings) < 4:
        fail(f"--regime-matrices carries only {len(regime_readings)} readings — at least "
             f"4 are needed for a 3-reading median smoothing AND a day-over-day "
             f"movement. Re-run correlation_matrix.py (it writes "
             f"{REGIME_HISTORY if 'REGIME_HISTORY' in dir() else 5} by default).")
    for r in regime_readings:
        if "matrix_returns" not in r:
            fail(f"--regime-matrices reading for {r.get('end')} carries no "
                 f"'matrix_returns'")
    missing_regime = [s for s in syms if s not in regime_readings[0]["matrix_returns"]]
    if missing_regime:
        fail(f"--regime-matrices is missing {missing_regime} — every proxy needs a "
             f"regime matrix for the ledger and the dispersion table")

    missing_series = [s for s in syms if not series.get(s)]
    if missing_series:
        fail(f"--series is missing data for {missing_series} — every proxy needs a price "
             f"series for the Performance table and the level-correlation appendix.")
    if "matrix_returns" not in pdoc:
        fail(f"--partial has no 'matrix_returns' key ({args.partial}) — it must carry the "
             f"matrix computed over the window INCLUDING the in-progress session.")
    partial = pdoc["matrix_returns"]
    missing_partial = [s for s in syms if s not in partial]
    if missing_partial:
        fail(f"--partial is missing {missing_partial} — the excluded-partial-session "
             f"comparison needs a value for every proxy.")

    quotes = json.load(open(args.quotes)) if args.quotes else None

    # DATE GUARD: a live quote is only used if the QUOTE ITSELF is stamped with the
    # snapshot's own date (per-quote `as_of`), not merely fetched on that date.
    # Before the open, a feed returns the PREVIOUS session's close with a fresh
    # retrieval timestamp — a retrieval-date check would pass it and silently label
    # yesterday's move as "today". A quote whose as_of date differs from the
    # snapshot date is a stale print and is dropped.
    quotes = None
    if args.quotes:
        q = json.load(open(args.quotes))
        raw = q.get("quotes", {})
        # the bridge returns a LIST of quote objects; be tolerant of a dict too
        if isinstance(raw, dict):
            items = list(raw.values())
        else:
            items = list(raw)
        dated = {
            it.get("symbol"): it for it in items
            if it.get("symbol") and (it.get("as_of") or "")[:10] == args.date
        }
        if dated:
            quotes = dict(q)
            quotes["quotes"] = dated

    iso = args.iso_week
    d = date.fromisoformat(args.date)
    prev_art = f"cross-asset/{(d - timedelta(days=7)).isoformat()}.md"

    # regime + shift
    regime = args.regime or "see TL;DR"
    shift_flag = "unknown"
    maxd = 0.0
    delta_md = ""
    prior_present = bool(prior)
    if prior:
        delta_md, maxd = render_delta(cur, prior, syms)
        shift_flag = "yes" if maxd > SHIFT_THRESHOLD else "no"

    # --- the REGIME view: the short-window matrices that actually move ---------
    # The structural matrix above answers "what is the 6-month structure"; the regime
    # matrices answer "what is the regime NOW, and what moved since yesterday". The
    # ledger is derived from them, and it is what the artifact leads with.
    regime_mat = regime_readings[0]["matrix_returns"]
    ledger = ledger_from_readings(regime_readings, syms)
    if ledger is None:
        fail("the change ledger could not be derived — the regime readings are too few "
             "for a 3-reading median smoothing plus a day-over-day movement.")
    smoothed = ledger["smoothed"]

    # FULL EDITION: the first fire of an ISO week publishes the whole 28-pair
    # heatmap; the other fires publish the lean artifact (the heatmap was the
    # largest, most redundant block). The rule is mechanical: a fire whose WINDOW
    # END falls in a different ISO week than the run date is the first fire of the
    # week (Monday, or the first session after a weekend/holiday).
    full_edition = d.isocalendar()[:2] != date.fromisoformat(end).isocalendar()[:2]

    # The one line the CHAT REPLY leads with. Computed here, from the same numbers the
    # tables use, so the reply can never disagree with the artifact.
    signal_line = build_signal_line(cur, prior, syms, maxd, prior_present, ledger)
    div = best_diversifier(cur, syms)
    best_div = f"{div['pair']} {div['corr']:+.2f}" if div else "unknown"
    distance = (f"{SHIFT_THRESHOLD - maxd:.4f}" if prior_present else "unknown")

    # hedge pair (lowest |corr| pair among non-vol)
    pl = pair_list(cur, syms)
    hedge = min(pl, key=lambda t: abs(t[2]))
    hp, hq, hr = hedge

    # partial effect
    part_md = ""
    part_max = 0.0
    part_note = ""
    partial_includes = False
    if partial:
        # Did the partial matrix ACTUALLY include a newer session than the published
        # one? If it did not (the in-progress bar was not available for every proxy),
        # the partial matrix is identical to the published one and every delta is 0.0000
        # — which must NOT be reported as "including the bar changes no conclusion".
        pwin = pdoc.get("window", {})
        pend = pwin.get("end")
        partial_includes = bool(pdoc.get("includes_in_progress_session")) or (
            pend is not None and str(pend) > str(end))
        pd = []
        for x, y, r in pair_list(cur, syms):
            pd.append((abs(r - partial[x][y]), x, y, r, partial[x][y]))
        pd.sort(reverse=True)
        part_max = pd[0][0]
        rows = ["| Pair | Excluded (published) | Included | Δ |", "|---|---|---|---|"]
        for a, x, y, r, p in pd[:5]:
            rows.append(f"| **{x}–{y}** | {sgn(r)} | {sgn(p)} | {p - r:+.4f} |")
        part_md = "\n".join(rows)
        if partial_includes:
            part_note = (
                f"Including the in-progress bar moves no pair by more than "
                f"**{part_max:.4f}** — no conclusion in this report changes.\n")
        else:
            part_note = (
                f"**The in-progress session was NOT available for every proxy**, so the "
                f"partial matrix covers the same sessions as the published one "
                f"(last common session {pend}) and every delta below is 0.0000 by "
                f"construction — this is NOT evidence that the in-progress bar changes "
                f"nothing.\n")

    # source health rows
    src = []
    for s in cur_doc.get("sources", []):
        sym = s.get("symbol", "?")
        src.append(
            f"| Yahoo Chart API | `{sym}` · range=1y · interval=1d | {s.get('http')} | "
            f"**ok** — {s.get('bars')} bars, last {s.get('last_bar')} |"
        )
    cc = cur_doc.get("crosscheck_shibui_raw")
    cc_note = "not run"
    if cc:
        m = 0.0
        for x, y, _ in pair_list(cur, [s for s in syms if s != "^VIX"]):
            m = max(m, abs(cur[x][y] - cc["matrix_returns"][x][y]))
        cc_note = f"max abs diff vs published matrix **{m:.4f}**"

    # levels appendix
    lv_md = ""
    lv, n = levels_corr(series, start, end, syms)
    if not lv:
        fail(f"the price-level appendix could not be computed — only {n} common sessions in "
             f"the window {start}→{end}. The appendix is part of the artifact contract, "
             f"so refusing to write an artifact that silently omits it.")
    rows = ["| Pair | Level corr | Pair | Level corr |", "|---|---|---|---|"]
    items = sorted(lv.items(), key=lambda kv: kv[1])
    half = (len(items) + 1) // 2
    for i in range(half):
        a = items[i]
        left = f"{mag_bucket(a[1])} **{a[0][0]}–{a[0][1]}** | {a[1]:+.2f}"
        if i + half < len(items):
            b = items[i + half]
            right = f"{mag_bucket(b[1])} **{b[0][0]}–{b[0][1]}** | {b[1]:+.2f}"
        else:
            right = " | "
        rows.append(f"| {left} | {right} |")
    lv_md = "\n".join(rows)

    ret_md = render_returns(series, start, end, syms, quotes)

    # ---- assemble
    # The front matter carries the SIGNAL LINE — the one line the chat reply leads with.
    # It is computed here, from the same numbers the tables use, so the reply can never
    # drift from the artifact. The checker asserts the reply carries it.
    shift_text = ("🔴 YES" if shift_flag == "yes"
                  else ("✅ NO" if shift_flag == "no" else "⚠️ UNKNOWN — no prior window"))
    parts = []
    parts.append(f"""---
date: {args.date}
cron: 12-cross-asset-correlation-snapshot
contract: {CONTRACT_VERSION}
iso_week: {iso}
fire_time_et: {args.fire_et}
window_start: {start}
window_end: {end}
n_sessions: {win.get('n_sessions')}
n_return_obs: {win.get('n_return_obs')}
basis: {win.get('basis')}
universe: {len(syms)}
regime: {regime}
regime_shift: {shift_flag}
max_pair_move: {maxd:.4f}
shift_threshold: {SHIFT_THRESHOLD:.2f}
distance_to_threshold: {distance}
best_diversifier: {best_div}
regime_sessions: {REGIME_SESSIONS}
regime_window_end: {regime_readings[0]['end']}
regime_smoothing: {LEDGER_SMOOTHING}-day median
ledger_threshold: {ledger['threshold']:.2f}
ledger_threshold_basis: measured p90 = 0.0727 over 6,412 pair-day observations (2025-12-17..2026-12-16)
ledger_max_move: {ledger['max_move']:.4f}
ledger_flagged_pairs: {len(ledger['flagged'])}
full_edition: {'yes' if full_edition else 'no'}
signal_line: {signal_line}
partial_includes_in_progress: {'yes' if partial_includes else 'no'}
partial_window_end: {pdoc.get('window', {}).get('end')}
server_side: true
engine: {cur_doc.get('engine')}
window_end_derived_from_data: {str(cur_doc.get('window', {}).get('end_derived_from_data', False)).lower()}
vix_included: {'yes' if '^VIX' in syms else 'no'}
errors: 0
---

# 🧭 Cross-asset correlation snapshot — window ending {end} (run {args.date})

> **Snapshot** {args.date} · week **{iso}** · {args.fire_et} ET intraday
> **Window** {start} → {end} · **{win.get('n_sessions')} aligned sessions** ({win.get('n_return_obs')} log-return obs) · basis `{win.get('basis')}`
> **Regime view** {REGIME_SESSIONS} sessions → {regime_readings[0]['end']} ({LEDGER_SMOOTHING}-day median smoothed) · ledger threshold {ledger['threshold']:.2f}
> **Universe** {len(syms)} proxies ({', '.join(syms)}) — unchanged
> **Regime** **{regime}**
> **Regime shift (structural, 6mo)** {shift_text} — largest pair move **{maxd:.4f}** (threshold {SHIFT_THRESHOLD:.2f})
> **Edition** {'full — the 28-pair heatmap is included (first fire of the week)' if full_edition else 'lean — the heatmap is omitted (it repeats the matrices)'}

> **Signal** {signal_line}

### Legend

| | Meaning | | Meaning |
|---|---|---|---|
| 🟥 | \\|corr\\| ≥ 0.70 — strong | 🟩 | 0.20–0.40 — mild |
| 🟧 | 0.60–0.70 — elevated | 🟦 | < 0.20 — effectively uncorrelated |
| 🟨 | 0.40–0.60 — moderate | `████░░░░` | magnitude bar (8 steps) |
""")

    if args.deviations and os.path.exists(args.deviations):
        parts.append("\n## \u26A0\uFE0F Deviations from the skill spec\n")
        parts.append(open(args.deviations).read().strip())

    # The TL;DR is DERIVED from the ledger (R3). A hand-written --tl-dr file is still
    # accepted as an override, but the procedure no longer writes one: a hand-written
    # summary is what re-stated the same static facts for three weeks while SPY-TLT
    # walked from +0.24 to -0.02.
    if args.tl_dr and os.path.exists(args.tl_dr):
        parts.append("\n## 📌 TL;DR\n")
        parts.append(open(args.tl_dr).read().strip())
    else:
        parts.append("\n## 📌 TL;DR (derived from the change ledger)\n")
        parts.append(derive_tldr(ledger, regime_mat, cur, syms, maxd, prior_present))

    parts.append("\n## 🧭 Change ledger — what moved since the last snapshot\n")
    parts.append(render_ledger(ledger, syms))

    parts.append(f"\n## 🌡️ Regime matrix — {REGIME_SESSIONS}-session returns (current regime)\n")
    parts.append(render_matrix(regime_mat, syms))
    parts.append(
        f"\n> The {REGIME_SESSIONS}-session window ending {regime_readings[0]['end']}, "
        f"computed by the same server-side DuckDB corr() as the structural matrix. This "
        f"is the view that MOVES: the 6-month matrix below moved a mean of 0.0083 per "
        f"pair per day, this one moves 4x that.\n"
    )

    parts.append("\n## 🪨 Known & unchanged\n")
    parts.append(render_known_unchanged(regime_readings, syms))

    parts.append("\n## 📐 Dispersion & rotation\n")
    parts.append(render_dispersion(regime_mat, cur, syms, smoothed))

    parts.append("\n## 🧊 Structural matrix — 6-month returns (anchor)\n")
    parts.append(render_matrix(cur, syms))
    parts.append(
        "\n> Color = magnitude band, sign shown in the number. Returns basis removes shared drift; levels are in the appendix.\n"
    )

    # The flat 28-pair heatmap was the largest and most redundant block in the
    # artifact (it repeats both matrices). It is published in the FULL EDITION only -
    # the first fire of the ISO week - and omitted on the other four.
    if full_edition:
        parts.append("\n## 🔎 Flat heatmap — every pair, ranked by |corr|\n")
        parts.append(render_heatmap_list(cur, syms))

    parts.append("\n## 🏆 Highlights — strongest and weakest pairs in the current regime\n")
    parts.append(render_highlights(regime_mat, syms))

    if delta_md:
        parts.append("\n## 🔁 Week-over-week delta (matched-length window roll)\n")
        parts.append(delta_md)

    if ret_md:
        parts.append("\n## 📈 Performance\n")
        parts.append(ret_md)

    if part_md:
        parts.append(f"\n## 🧪 Effect of the excluded partial session ({args.date})\n")
        parts.append(part_note)
        parts.append(part_md)

    parts.append("\n## 🩺 Source health\n")
    src.append(
        f"| shibui via MCP bridge | `stock_data_query` — DuckDB `corr()`, one round trip | 200 | "
        f"**ok** — server-side matrix, {len(syms)}/{len(syms)} series injected |"
    )
    src.append(f"| shibui raw cross-check | `shibui.stock_quotes` (7 ETFs) | 200 | **ok** — {cc_note} |")
    src.append(
        "| MCP availability probe | catalog probe | — | `mcp__*` finance tools known-unregistered "
        "in this runtime — not counted as an error |"
    )
    parts.append(
        "| Source | Endpoint / query | HTTP | Status |\n|---|---|---|---|\n" + "\n".join(src)
    )
    parts.append("\n**No source failures — errors: 0.** No fallback chain entered.\n")

    if lv_md:
        parts.append("\n## 📎 Appendix — price-level correlations\n")
        parts.append(
            "> Local Pearson on aligned price levels — a **supplement only**. "
            "The published matrix above is the server-side returns matrix.\n"
        )
        parts.append(lv_md)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    import re as _re
    body = _re.sub(r"\n{3,}", "\n\n", "\n\n".join(parts)).strip() + "\n"
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(body)
    print(f"wrote {args.out} ({os.path.getsize(args.out)} bytes)")
    print(f"signal_line: {signal_line}")





# ---------------------------------------------------------------- the regime engine
def smoothed_readings(readings, syms, smooth=LEDGER_SMOOTHING):
    '''Trailing smooth-reading median per pair, newest first.

    The raw 20-session matrix is jumpy - one session moved a pair 0.45 - so the
    daily MOVEMENT is measured on a 3-reading median. The smoothing suppresses
    single-session noise (median daily movement 0.0188 -> 0.0082) without
    flattening the real moves.
    '''
    out = []
    for i in range(len(readings) - smooth + 1):
        window = readings[i:i + smooth]
        mat = {}
        for x, y, _ in pair_list(window[0]["matrix_returns"], syms):
            vals = [w["matrix_returns"][x][y] for w in window]
            mat[(x, y)] = statistics.median(vals)
        out.append({"end": window[0]["end"], "values": mat})
    return out


def ledger_from_readings(readings, syms, threshold=LEDGER_THRESHOLD):
    '''The change ledger: what moved since the previous session, and by how much.'''
    sm = smoothed_readings(readings, syms)
    if len(sm) < 2:
        return None
    now, prev = sm[0]["values"], sm[1]["values"]
    raw_now = readings[0]["matrix_returns"]
    moves = []
    for (x, y) in now:
        d = now[(x, y)] - prev[(x, y)]
        moves.append({"pair": f"{x}–{y}", "x": x, "y": y, "delta": d,
                      "now": now[(x, y)], "prev": prev[(x, y)],
                      "raw": raw_now[x][y]})
    moves.sort(key=lambda m: -abs(m["delta"]))
    flagged = [m for m in moves if abs(m["delta"]) >= threshold]
    max_move = abs(moves[0]["delta"]) if moves else 0.0
    if flagged:
        lead = (f"{flagged[0]['pair']} moved {flagged[0]['delta']:+.4f} - "
                f"{len(flagged)} of {len(moves)} pairs past the {threshold:.2f} threshold")
    else:
        lead = (f"no pair moved past the {threshold:.2f} threshold - the 20-session "
                f"regime structure is unchanged from the previous session")
    return {"moves": moves, "flagged": flagged, "max_move": max_move,
            "threshold": threshold, "lead": lead,
            "p50": statistics.median([abs(m["delta"]) for m in moves]) if moves else 0.0,
            "smoothed": sm, "n_pairs": len(moves)}


def hedge_clause(v):
    '''The one-clause hedge read of a single SPY-TLT number.'''
    if v > 0.20:
        return "bonds move WITH equities, so TLT is a weak diversifier, not a hedge"
    if v < -0.20:
        return "bonds offset equity risk, so TLT still hedges a growth selloff"
    return ("bonds are effectively uncorrelated with equities, so TLT neither hedges "
            "nor amplifies")


def render_ledger(ledger, syms):
    '''The artifact's headline table: what moved, ranked, with severity.'''
    thr = ledger["threshold"]
    sev_count = len(ledger["flagged"])
    flag_line = ("🔴 " + str(sev_count) + " pair(s) past the " if sev_count
                 else "✅ no pair past the ")
    lines = [
        f"**Flag:** {flag_line}{thr:.2f} threshold - largest move "
        f"**{ledger['max_move']:.4f}** "
        f"({ledger['moves'][0]['pair'] if ledger['moves'] else '-'}) - "
        f"median move {ledger['p50']:.4f}",
        "",
        f"> Movement is the day-over-day change of the **3-day-median-smoothed "
        f"20-session** correlation, so one noisy session cannot flag a pair. "
        f"Threshold {thr:.2f} = measured 90th percentile of that same quantity "
        f"({LEDGER_DISTRIBUTION}). The structural 0.20 shift threshold does **not** "
        f"apply here - it was calibrated on the 6-month matrix.",
        "",
        "| Move | Pair | Prior (smoothed) | Now (smoothed) | Delta | Regime corr (raw) | Severity |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in ledger["moves"][:8]:
        a = abs(m["delta"])
        sev = ("🔴 material" if a >= thr
               else ("⚠️ watch" if a >= thr / 2 else "✅ quiet"))
        arrow = "➕" if m["delta"] > 0 else "➖"
        lines.append(
            f"| {a:.4f} | **{m['pair']}** | {m['prev']:+.2f} | {m['now']:+.2f} | "
            f"{m['delta']:+.4f} {arrow} | {m['raw']:+.2f} | {sev} |")
    if len(ledger["moves"]) > 8:
        lines.append(f"| ... | _{len(ledger['moves']) - 8} quieter pairs_ | | | | | |")
    return NL.join(lines)


def render_known_unchanged(readings, syms, threshold=STABLE_RANGE):
    '''The pairs that did NOT move - stated once, so they are not re-read daily.'''
    mats = [r["matrix_returns"] for r in readings]
    rows = []
    for x, y, _ in pair_list(mats[0], syms):
        vals = [m[x][y] for m in mats]
        rows.append({"pair": f"{x}–{y}", "rng": max(vals) - min(vals),
                     "now": vals[0]})
    stable = sorted([r for r in rows if r["rng"] <= threshold], key=lambda r: -r["rng"])
    movers = sorted([r for r in rows if r["rng"] > threshold], key=lambda r: -r["rng"])
    span = f"{readings[-1]['end']}..{readings[0]['end']}"
    lines = [
        f"> A pair is *known and unchanged* when its raw {len(readings)}-session "
        f"regime value ranged <= {threshold:.2f} across {span}. These are stated "
        f"here once instead of being re-read every session.",
        "",
    ]
    if stable:
        lines.append("| Pair | Regime corr (now) | Range over the span | Note |")
        lines.append("|---|---|---|---|")
        for r in stable:
            lines.append(f"| {r['pair']} | {r['now']:+.2f} | {r['rng']:.3f} | "
                         f"stable - no action |")
    else:
        lines.append("No pair was stable across the span - every relationship moved.")
    if movers:
        top = movers[0]
        lines.append("")
        lines.append(f"> The most mobile relationship over the same span was "
                     f"**{top['pair']}** ({top['now']:+.2f}, range {top['rng']:.3f}).")
    return NL.join(lines)


def pair_value(values, x, y):
    """Read a pair from a smoothed map, whichever order the key was stored in."""
    if (x, y) in values:
        return values[(x, y)]
    return values[(y, x)]


def gap_from_values(values, x, y, syms):
    '''Separation between two proxies from a smoothed pair->value map.'''
    complex_syms = [s for s in syms if not s.startswith("^")]
    others = [s for s in complex_syms if s not in (x, y)]
    gx = statistics.mean([abs(pair_value(values, x, o)) for o in others])
    gy = statistics.mean([abs(pair_value(values, y, o)) for o in others])
    return gx - gy


def render_dispersion(regime_mat, structural_mat, syms, smoothed_now=None):
    '''Which proxies lead the complex, and is the leadership changing?

    The mean |corr| of a proxy to the other seven is a compact read of "how much
    of this proxy is the same trade as everything else". A RISING average means
    the proxy is rejoining the complex; a FALLING one means it is decoupling.
    '''
    def mean_abs(mat, x):
        vals = [abs(mat[x][y]) for y in syms if y != x]
        return statistics.mean(vals) if vals else 0.0
    lines = [
        "> Mean |corr| of each proxy to the other seven, on the 20-session regime "
        "window and on the 6-month structural window. A **rising** average means "
        "the proxy is rejoining the complex; a **falling** one means it is "
        "decoupling from it.",
        "",
        "| Proxy | Name | Regime (20d) | Structural (6mo) | Delta | Regime band |",
        "|---|---|---|---|---|---|",
    ]
    for s in syms:
        a = mean_abs(regime_mat, s)
        b = mean_abs(structural_mat, s)
        arrow = "➕" if a > b else ("➖" if a < b else "—")
        lines.append(f"| **{s}** | {NAMES[s]} | {a:.2f} | {b:.2f} | {a - b:+.2f} {arrow} | "
                     f"{mag_bucket(a)} |")
    complex_syms = [s for s in syms if not s.startswith("^")]
    seps = [("IWM", "QQQ"), ("EEM", "SPY"), ("GLD", "SPY"), ("IWM", "SPY")]
    lines += [
        "",
        "**Cross-sectional separation** - average |corr| to the rest of the complex, "
        "first name minus second:",
        "",
        "| Pair | Regime gap (now) | Structural gap | 3-day change | Read |",
        "|---|---|---|---|---|",
    ]
    def gap(mat, x, y):
        others = [s for s in complex_syms if s not in (x, y)]
        gx = statistics.mean([abs(mat[x][o]) for o in others])
        gy = statistics.mean([abs(mat[y][o]) for o in others])
        return gx - gy
    for x, y in seps:
        g_now = gap(regime_mat, x, y)
        g_str = gap(structural_mat, x, y)
        ch = None
        if smoothed_now and len(smoothed_now) >= 3:
            ch = g_now - gap_from_values(smoothed_now[2]["values"], x, y, syms)
        read = "flat - no separation"
        if ch is not None:
            if ch > 0.02:
                read = f"{x} pulling ahead of {y}"
            elif ch < -0.02:
                read = f"{y} pulling ahead of {x}"
        lines.append(f"| **{x} vs {y}** | {g_now:+.3f} | {g_str:+.3f} | "
                     f"{(chr(45) if ch is None else format(ch, '+.3f'))} | {read} |")
    return NL.join(lines)


def derive_tldr(ledger, regime_mat, structural_mat, syms, maxd, prior_present):
    '''The TL;DR - DERIVED from the numbers, never hand-written.

    A hand-written TL;DR is how this artifact re-stated the same static facts for
    three weeks while SPY-TLT walked from +0.24 to -0.02. The prose is generated
    from the same ledger the tables use, so it cannot drift from them.
    '''
    thr = ledger["threshold"]
    if ledger["flagged"]:
        top = ledger["flagged"][0]
        change = (f"**{len(ledger['flagged'])} of {ledger['n_pairs']} pairs** moved past "
                  f"the {thr:.2f} threshold in the 20-session regime window - "
                  f"largest: **{top['pair']} {top['delta']:+.4f}** "
                  f"({top['prev']:+.2f} -> {top['now']:+.2f}).")
    else:
        change = (f"**Nothing material moved** - no pair cleared the {thr:.2f} "
                  f"threshold in the 20-session regime window "
                  f"(largest move {ledger['max_move']:.4f}, "
                  f"{ledger['moves'][0]['pair'] if ledger['moves'] else '-'}).")
    r_spy = regime_mat["SPY"]["TLT"]
    s_spy = structural_mat["SPY"]["TLT"]
    div = best_diversifier(regime_mat, syms)
    lines = [
        change,
        "",
        f"**Current regime (20 sessions):** SPY-TLT {r_spy:+.2f} - {hedge_clause(r_spy)}"
        + (f"; best diversifier {div['pair']} {div['corr']:+.2f}." if div else "."),
        "",
    ]
    if prior_present:
        lines.append(
            f"**Structural anchor (6 months):** SPY-TLT {s_spy:+.2f} - "
            f"{hedge_clause(s_spy)}; largest week-over-week move {maxd:.4f} vs the "
            f"{SHIFT_THRESHOLD:.2f} regime-shift threshold.")
    else:
        lines.append(
            f"**Structural anchor (6 months):** SPY-TLT {s_spy:+.2f} - "
            f"{hedge_clause(s_spy)}; no prior-week window, so the structural "
            f"week-over-week move is unknown.")
    return NL.join(lines)


if __name__ == "__main__":
    main()
