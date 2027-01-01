#!/usr/bin/env python3
"""
check_premarket_refresh.py — assert the cron #26b pre-market-refresh artifact contract.

Do not eyeball it. Cron #26b is the only routine in this cluster with NO machine gate: its
decision-bearing sections (## Bottom line, ## What to watch at the open, ## Gap quality) were
rewritten on 2026-11-07 and had exactly one live fire before this checker existed. Two
consecutive fires then published DIFFERENT skeletons (7 front-matter keys vs 11, unnumbered
sections vs numbered, gap-quality before the top-of-book vs after it) and two published a thin
tape block that silently showed 18 of 44 and 20 of 48 qualifying names. A reader cannot see
those defects and a linter that checks only "the file is non-empty" will not find them.

This script turns the acceptance criteria into machine assertions, so a run that breaks the
contract FAILS instead of shipping.

USAGE
    python3 check_premarket_refresh.py --md daily-briefs/<date>-pre-market-refresh.md \
                                       --csv daily-briefs/<date>-pre-market-refresh.csv \
                                       [--morning-csv daily-briefs/<date>-pre-market.csv] \
                                       [--reply <reply.txt>]

Exit codes: 0 = contract satisfied; 1 = at least one FAIL (each is printed).
"""

import argparse
import csv
import os
import re
import sys

# v4 (2026-11-20) adds GQ-NONE-COUNT: the published "NONE is a finding: N of the M headline
# names" must be the gap-quality table's own count and the table's own size. Measured on the
# 2026-11-20 fire: the sentence read "17 of the 25 headline names" while the table carried 21
# rows - a hardcoded denominator that a green gate passed.
# v3 (2026-11-20) replaces the v2 row quotas with what the screen actually supplies: the
# headline tables carry the TOP 15 / TOP 10 of the gate-passing set - a CAP, not a quota. On
# the 2026-11-20 fire only 11 of the 181 band gainers cleared Gate A + Gate B, so the honest
# artifact published 11 gainer rows and v2's `== 15` rejected it - a rule that could only be
# satisfied by publishing names that FAIL the gates. v3 recomputes the qualifying set from the
# published CSV and adds three assertions: TOPG-ROWS / TOPD-ROWS (the row counts are the
# screen's, not the artifact's), TOPG-SHOWS-N-OF-M / TOPD-SHOWS-N-OF-M (the section publishes
# what it carries, so a short table cannot read as a complete one) and TOP-CLEARING-COUNTS (the
# counts the section publishes are the screen's).
# v2 (2026-11-19) adds three assertions the 2026-11-19 artifact needed and did not have:
# NO-MISSING-NUMBER (a bare "?" is a hole - the placeholder list held only "???"),
# LIVE-SESSION-CONSISTENT (the GATE WINS: an artifact may not call the session not live
# beside `market_open_at_pull: true`) and GAP-DIRECTION (a gap-DOWN name that moved toward
# zero narrowed its decline, it did not "extend its gap").
CONTRACT_VERSION = "premarket-refresh-v6"
# v6 (2027-01-01) adds the SCAN-LINE rules: the artifact opens with the fleet's scan line, and
# that line's state must agree with the front matter's `degraded_sources` count - which is the
# same number the reply's `errors:` line carries. v5 is superseded and still named here so the
# version marker in the procedure's fetch ladder keeps working.
PREMARKET_REFRESH_V5 = "premarket-refresh-v5"

# ---- the pinned front matter, in order (the spec's "The artifact skeleton — PINNED") ----
REQUIRED_FM = ["date", "cron", "fire_time_et", "snapshot_et", "source", "status",
               "degraded_sources",
               "changes_since_morning", "up_3pct", "down_3pct", "screen_complete"]
OPTIONAL_FM = ["routine", "pull_late", "market_open_at_pull", "morning_brief",
               # 2026-12-27: the window check V3 labels (PROMPT-BLOCKS.md, RUN STATUS) - #26b is
               # the routine most often stalled, so it must be able to say so in its front matter.
               "run_status", "lag_min", "session_close_et", "early_close"]
CRON_VALUE = "26-agentic-pre-market-brief-refresh"

# ---- the pinned section skeleton (prefix-matched, so "### Thin tape — …" still matches) ----
SKELETON = [
    "## Bottom line",
    "## What to watch at the open",
    "## 1. Refreshed top-of-book",
    "### Top 15 gainers",
    "### Top 10 decliners",
    "### Thin tape",
    "### Tail - refreshed",
    "## 2. Gap quality",
    "## 3. What changed since the morning brief",
    "## 4. Verdict",
    "## 5. Source health",
]

# ---- the Driver vocabulary (the spec's fixed table) ----
DRIVERS = {"CASH-OUT", "CASH-IN", "LIABILITY-RESOLVED", "ASSET-VALUE", "EARNINGS-RAISE",
           "EARNINGS-RECONFIRM", "EARNINGS-CUT", "CORPORATE-EVENT", "SECTOR-BETA", "NONE",
           "unclassified"}
SETUP_CLASSES = {"CASH-OUT", "CASH-IN", "LIABILITY-RESOLVED", "ASSET-VALUE", "EARNINGS-RAISE"}

CSV_HEADER = ["ticker", "name", "premarket_close", "premarket_change_pct", "premarket_volume",
              "avg_volume_30d", "pct_of_adv", "prior_close", "prior_session_change_pct",
              "live_close", "live_change_pct", "live_volume", "market_cap", "sector", "exchange",
              "screen_complete"]

SIDE_WORDS = ("back to/below", "below", "above", "reclaim", "above/below")
PLACEHOLDERS = ("TODO", "TBD", "FIXME", "XXX", "<", ">", "{{", "}}", "PLACEHOLDER", "???")

RESULTS = []


def check(ok, name, detail=""):
    RESULTS.append((bool(ok), name, detail))
    return bool(ok)


def read(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return f.read()


def parse_front_matter(text):
    if not text.startswith("---"):
        return None, []
    end = text.find("\n---", 3)
    if end < 0:
        return None, []
    block = text[3:end].strip("\n")
    fm = {}
    for line in block.split("\n"):
        if ":" in line:
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    return fm, block.split("\n")


def headings(text):
    out = []
    in_fence = False
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if re.match(r"^#{2,3} ", line):
            out.append(line.strip())
    return out


def table_rows(text, header_contains):
    """Rows of the first markdown table whose header contains every token in header_contains."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(any(tok.lower() in c.lower() for c in cells) for tok in header_contains):
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                rc = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in rc):
                    rows.append(rc)
                j += 1
            return rows, cells
    return [], []


def num(s):
    """Parse a number out of a table cell; None when there is none."""
    if s is None:
        return None
    t = s.replace(",", "").replace("$", "").replace("%", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", t)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


# ---- the gates (the morning brief's skill spec, Step 2b) ----
GATE_A_VOL = 100_000          # pre-market volume, shares
GATE_A_CAP = 200_000_000     # ... or a >= $200m cap with >= 10,000 pre-market shares
GATE_A_CAP_VOL = 10_000
GATE_B_CAP = 100_000_000     # the $100m quality floor


def qualifying(rows):
    """(gainers, decliners, band_gainers, band_decliners) computed from the PUBLISHED CSV.

    Gate A: pre-market volume >= 100,000 shares, OR a >= $200m cap with >= 10,000 pre-market
    shares. Gate B: a >= $100m market cap. The CSV publishes the reconciled cap; an empty cap
    fails Gate B here exactly as it fails in the builder (a missing cap is never 0).
    """
    up = dn = b_up = b_dn = 0
    for r in rows:
        if len(r) < 13:
            continue
        ch = num(r[3])
        if ch is None:
            continue
        pv = num(r[4]) or 0
        cap = num(r[12]) or 0
        gate_a = pv >= GATE_A_VOL or (cap >= GATE_A_CAP and pv >= GATE_A_CAP_VOL)
        gate_b = cap >= GATE_B_CAP
        if ch > 0:
            b_up += 1
            if gate_a and gate_b:
                up += 1
        elif ch < 0:
            b_dn += 1
            if gate_a and gate_b:
                dn += 1
    return up, dn, b_up, b_dn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", required=True)
    ap.add_argument("--csv", dest="csv_path", required=True)
    ap.add_argument("--morning-csv", dest="morning_csv", default=None)
    ap.add_argument("--reply", default=None)
    args = ap.parse_args()

    text = read(args.md)
    if text is None:
        print("FAIL MD-READ — %s is missing" % args.md)
        return 1

    # The companion CSV is read FIRST: the headline tables' expected row counts are computed from
    # it (the gate-passing set), so a table that publishes fewer rows than the screen supplies
    # is a FAILURE and a table that publishes more is a FAILURE too.
    csv_text = read(args.csv_path)
    header, rows = [], []
    if csv_text is None:
        check(False, "CSV-READ", "%s is missing" % args.csv_path)
    else:
        with open(args.csv_path, newline="", encoding="utf-8") as f:
            rdr = csv.reader(f)
            header = next(rdr, [])
            rows = list(rdr)
    # The gate-passing set, recomputed from the published CSV. The headline tables carry the
    # TOP 15 / TOP 10 of it - a CAP, not a quota (see TOPG-ROWS below).
    q_up, q_dn, band_up, band_dn = qualifying(rows)
    exp_gain = min(15, q_up)
    exp_decl = min(10, q_dn)

    # ---------------- front matter ----------------
    fm, _ = parse_front_matter(text)
    if not check(fm is not None, "FM-PARSE", "front matter block"):
        report()
        return 1
    missing = [k for k in REQUIRED_FM if k not in fm]
    check(not missing, "FM-KEYS", "missing: %s" % ", ".join(missing))
    extra = [k for k in fm if k not in REQUIRED_FM and k not in OPTIONAL_FM]
    check(not extra, "FM-NO-EXTRA-KEYS", "unpinned keys: %s" % ", ".join(extra))
    check(fm.get("cron") == CRON_VALUE,
          "FM-CRON", "cron is %r, expected %r" % (fm.get("cron"), CRON_VALUE))
    check(bool(re.match(r"^\d{4}-\d{2}-\d{2}$", fm.get("date", ""))),
          "FM-DATE", "date is %r" % fm.get("date"))
    check(bool(re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", fm.get("fire_time_et", ""))),
          "FM-FIRE-TIME", "fire_time_et is %r" % fm.get("fire_time_et"))
    check(bool(re.match(r"^\d{2}:\d{2}$", fm.get("snapshot_et", ""))),
          "FM-SNAPSHOT", "snapshot_et is %r" % fm.get("snapshot_et"))
    # ---- the scan line and the degraded-source count (2027-01-01) ----
    # The artifact must open with the fleet's scan line, and the line's state must agree with
    # the front matter. The reply COPIES this line, so a wrong one here becomes a wrong reply.
    ds = str(fm.get("degraded_sources", "")).strip()
    n_deg = int(ds) if ds.isdigit() else -1
    check(ds.isdigit(), "FM-DEGRADED-SOURCES", "degraded_sources is %r" % fm.get("degraded_sources"))
    check(fm.get("status") in ("ok", "degraded"), "FM-STATUS", "status is %r" % fm.get("status"))
    check((fm.get("status") == "ok") == (n_deg == 0), "FM-STATUS-AGREES",
          "status %r with degraded_sources %r" % (fm.get("status"), ds))
    _lines = text.splitlines()
    _h1 = next((i for i, l in enumerate(_lines) if l.startswith("# ")), None)
    _scan = ""
    if _h1 is not None:
        for _l in _lines[_h1 + 1:]:
            if _l.strip():
                _scan = _l.strip()
                break
    _m = re.match(r"^\*\*(OK|DEGRADED (\d+)) · ([^·]+) · ([^·]+)\*\*$", _scan)
    check(bool(_m), "SCAN-LINE", "the first line after the H1 is not a scan line: %r" % _scan[:80])
    if _m:
        _state = _m.group(1)
        _n = int(_m.group(2)) if _m.group(2) else 0
        check((_state == "OK" and n_deg == 0) or (_state.startswith("DEGRADED") and _n == n_deg),
              "SCAN-LINE-AGREES",
              "scan line %r vs degraded_sources %r" % (_scan[:70], ds))
        check(" · " in _scan and _scan.count(" · ") == 2, "SCAN-LINE-SEPARATORS",
              "the scan line must carry exactly two separators")
    for k in ("changes_since_morning", "up_3pct", "down_3pct"):
        check(str(fm.get(k, "")).strip().lstrip("-").isdigit(), "FM-INT-%s" % k,
              "%s is %r" % (k, fm.get(k)))
    check(fm.get("screen_complete") in ("true", "false"), "FM-SCREEN-COMPLETE",
          "screen_complete is %r" % fm.get("screen_complete"))

    # ---------------- the band-prose honesty rule ----------------
    # A truncated band is a FLOOR. The front matter says so (`screen_complete: false`), and the
    # PROSE must agree: a sentence that claims the counts are exact while the front matter says
    # the screen was truncated is the 2026-11-05 failure mode (a count that LOOKS exact and is
    # not) restated in the intro. Measured 2026-11-23: the builder's intro asserted "the
    # scanner's own `totalCount` matched the rows returned on each ... so the counts above are
    # exact, not floors" on a pull that returned 1000 rows against a totalCount of 1384, and
    # Source health printed rows against THEMSELVES ("1000/1000") and called the band exact -
    # and this checker passed the artifact on all 189 checks. A gate that cannot see the defect
    # it was written for is not a gate.
    if fm.get("screen_complete") == "false":
        low = text.lower()
        false_exact = [
            "the band counts are exact",
            "the published band counts are exact",
            "counts above are exact",
            "exact, not floors",
            "matched the rows returned on each",
            "held on each",
            "asserted `len(rows) == totalcount`",
        ]
        hits = [p for p in false_exact if p in low]
        check(not hits, "FM-FLOOR-NOT-EXACT",
              "screen_complete is false but the prose claims the band counts are exact: %s"
              % "; ".join(hits))
        # and the floor must be DISCLOSED as a FLOOR of the counts: a line that carries both
        # "floor" and "count", and no "not floors" (which is the opposite of a disclosure).
        # The thin tape's "$100M quality floor" is not a band-count floor and must not satisfy
        # this - a gate that passes on an unrelated line is a gate that cannot fail.
        disclosed = any(("floor" in l.lower()) and ("count" in l.lower())
                        for l in text.split("\n"))
        check(disclosed and ("not floor" not in low), "FM-FLOOR-DISCLOSED",
              "screen_complete is false but no band-count FLOOR is disclosed")

    # ---------------- skeleton ----------------
    hs = headings(text)
    idx, ok_order = 0, True
    missing_h = []
    for want in SKELETON:
        found = None
        for i in range(idx, len(hs)):
            if hs[i].startswith(want) or hs[i].startswith(want.split(" —")[0]):
                found = i
                break
        if found is None:
            ok_order = False
            missing_h.append(want)
        else:
            idx = found + 1
    check(ok_order, "SKELETON", "missing or out of order: %s" % "; ".join(missing_h))

    # ---------------- ## Bottom line ----------------
    bl = []
    if "## Bottom line" in text:
        seg = text.split("## Bottom line", 1)[1]
        seg = re.split(r"\n## ", seg, 1)[0]
        bl = [l.strip() for l in seg.split("\n") if re.match(r"^\s*[123]\.\s", l)]
    check(len(bl) == 3, "BL-THREE-LINES", "Bottom line has %d numbered lines" % len(bl))
    if bl:
        l1 = bl[0]
        check(bool(re.search(r"\d", l1)), "BL-L1-DIGIT", "line 1 carries no digit")
        check("invalidat" in l1.lower(), "BL-L1-INVALIDATION", "line 1 carries no 'invalidat*'")
        drv = None
        for d in sorted(DRIVERS, key=len, reverse=True):
            if d in l1:
                drv = d
                break
        cash = "no name carries an anchored catalyst" in l1.lower()
        if cash:
            check(True, "BL-L1-CASH-CASE", "no anchored catalyst declared")
        else:
            check(drv is not None, "BL-L1-DRIVER",
                  "line 1 names no Driver from the vocabulary")
            check(drv is not None and (drv + "+ANCHORED") in l1,
                  "BL-L1-ANCHORED",
                  "line 1's Driver is not %s+ANCHORED" % drv)
        check(bool(re.search(r"invalidat\w*\s+(?:by\s+)?", l1, re.I)) and
              ("prior close" in l1.lower() or "PM low" in l1.lower()),
              "BL-L1-LEVELS", "line 1 carries no invalidation level")
    for i, l in enumerate(bl):
        check(len(l) > 40, "BL-L%d-LENGTH" % (i + 1), "line %d is too short to be a decision" % (i + 1))

    # ---------------- ## What to watch at the open ----------------
    watch_rows, _ = table_rows(text, ["Prior close", "PM last", "PM low", "PM high", "Trigger",
                                      "Invalidation"])
    check(len(watch_rows) == 3, "WATCH-THREE", "watch table has %d rows" % len(watch_rows))
    for r in watch_rows:
        if len(r) < 7:
            check(False, "WATCH-COLUMNS", "row has %d columns" % len(r))
            continue
        check(all(r[i] for i in (1, 2, 3, 4, 5, 6)), "WATCH-LEVELS",
              "row %s has an empty level" % r[0])
        check(any(w in r[6].lower() for w in SIDE_WORDS), "WATCH-INVALIDATION-SIDE",
              "row %s's invalidation carries no side: %r" % (r[0], r[6]))

    # ---------------- ## Gap quality ----------------
    gq, gq_head = table_rows(text, ["Gap %", "PM range", "Hold %", "pm %ADV", "Driver",
                                    "Gap:raise", "Key level", "Invalidation"])
    check(len(gq) == exp_gain + exp_decl, "GQ-ROWS",
          "gap-quality table has %d rows; the headline tables carry %d gainers + %d decliners"
          % (len(gq), exp_gain, exp_decl))
    gq_tickers = []
    for r in gq:
        if len(r) < 11:
            check(False, "GQ-COLUMNS", "row has %d columns" % len(r))
            continue
        gq_tickers.append(r[0])
        d = r[7].strip()
        base = d[:-len("+ANCHORED")] if d.endswith("+ANCHORED") else d
        check(base in DRIVERS, "GQ-DRIVER-VOCABULARY",
              "%s's Driver %r is not in the fixed vocabulary" % (r[0], d))
        check(r[9].strip() != "", "GQ-KEY-LEVEL", "%s has no key level" % r[0])
        check(any(w in r[10].lower() for w in SIDE_WORDS), "GQ-INVALIDATION-SIDE",
              "%s's invalidation carries no side: %r" % (r[0], r[10]))
        check(num(r[2]) is not None, "GQ-GAP", "%s has no gap %%" % r[0])
    check(len(set(gq_tickers)) == len(gq_tickers), "GQ-UNIQUE", "duplicate ticker in gap quality")
    # The published "NONE is a finding" count must be the TABLE's count and the TABLE's size.
    # Measured 2026-11-20: the sentence read "17 of the 25 headline names" while the gap-quality
    # table carried 21 rows - the denominator was hardcoded, and a green gate passed it.
    m_none = re.search(r"`NONE` is a finding: (\d+) of the (\d+) headline names", text)
    gq_none = sum(1 for r in gq if len(r) > 7 and r[7].strip() == "NONE")
    check(m_none is not None and int(m_none.group(1)) == gq_none
          and int(m_none.group(2)) == len(gq),
          "GQ-NONE-COUNT",
          "the published NONE count does not match the gap-quality table (%d NONE of %d rows)"
          % (gq_none, len(gq)))

    # ---------------- top of book ----------------
    g_rows, _ = table_rows(text, ["Ticker", "Pre-market", "%", "Mkt cap", "Snapshot"])
    d_rows, _ = table_rows(text, ["Ticker", "Pre-market", "%", "Mkt cap", "Snapshot"])
    # the gainer and decliner tables have the same header — split by position. A block ends at
    # the next heading, a bold stand-alone paragraph ("**Thin tape** — …") or a blockquote.
    STOP = re.compile(r"^\s*(#{2,4} |\*\*[^*]+\*\*\s|>\s)")

    def rows_of(block):
        out = []
        for line in block.split("\n"):
            if STOP.match(line) and not line.startswith("|"):
                break
            if line.startswith("|") and not re.match(r"^\|[\s\-|:]+\|$", line):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if cells and cells[0] not in ("Ticker", "") and not set(cells[0]) <= set("-: "):
                    out.append(cells)
        return out

    def block_after(pattern):
        m = re.search(pattern, text)
        if not m:
            return ""
        seg = text[m.end():]
        out = []
        for line in seg.split("\n"):
            if STOP.match(line) and not line.startswith("|"):
                break
            out.append(line)
        return "\n".join(out)

    gain = rows_of(block_after(r"###\s*Top 15 gainers"))
    decl = rows_of(block_after(r"###\s*Top 10 decliners"))
    # The headline tables carry the TOP 15 / TOP 10 of the QUALIFYING set - a CAP, not a quota.
    # The qualifying set is recomputed from the published CSV (Gate A + Gate B), so the expected
    # row count is a fact about the screen that the artifact does not get to choose. Measured
    # 2026-11-20: only 11 of the 181 band gainers cleared both gates, so the honest artifact
    # published 11 gainer rows - and the v2 rule (`== 15`) rejected it, a rule that can only be
    # satisfied by publishing names that FAIL the gates. A thin tape is a valid result; what is
    # not allowed is a short table that reads as a complete one, so the section must publish
    # what it carries.
    check(len(gain) == exp_gain, "TOPG-ROWS",
          "gainers table has %d rows; %d band gainers clear both gates, so the table carries %d"
          % (len(gain), q_up, exp_gain))
    check(len(decl) == exp_decl, "TOPD-ROWS",
          "decliners table has %d rows; %d band decliners clear both gates, so the table carries %d"
          % (len(decl), q_dn, exp_decl))
    # ... and a SHORT table must SAY it is short, in the procedure's own "showing N of M" idiom.
    # The rule fires only when the table is short, so an artifact from a fat tape (15 of 15)
    # stays valid under the new gate; the disclosure is exactly what a short table needs.
    sec1 = block_after(r"##\s*1\.\s*Refreshed top-of-book")
    m_g = re.search(r"gainers:\s*showing\s+(\d+)\s+of\s+15", sec1)
    m_d = re.search(r"decliners:\s*showing\s+(\d+)\s+of\s+10", sec1)
    if exp_gain < 15:
        check(m_g is not None and int(m_g.group(1)) == exp_gain, "TOPG-SHOWS-N-OF-M",
              "the gainers table is short (%d of 15) and the section does not publish "
              "'gainers: showing %d of 15'" % (exp_gain, exp_gain))
    else:
        check(True, "TOPG-SHOWS-N-OF-M", "the gainers table is full (15 of 15)")
    if exp_decl < 10:
        check(m_d is not None and int(m_d.group(1)) == exp_decl, "TOPD-SHOWS-N-OF-M",
              "the decliners table is short (%d of 10) and the section does not publish "
              "'decliners: showing %d of 10'" % (exp_decl, exp_decl))
    else:
        check(True, "TOPD-SHOWS-N-OF-M", "the decliners table is full (10 of 10)")
    m_c = re.search(r"(\d+)\s+of\s+the\s+(\d+)\s+band\s+gainers\s+and\s+(\d+)\s+of\s+the\s+(\d+)"
                    r"\s+band\s+decliners\s+clear\s+both\s+gates", sec1)
    check(m_c is not None and int(m_c.group(1)) == q_up and int(m_c.group(2)) == band_up
          and int(m_c.group(3)) == q_dn and int(m_c.group(4)) == band_dn,
          "TOP-CLEARING-COUNTS",
          "the section's clearing counts do not match the screen (%d/%d gainers, %d/%d decliners)"
          % (q_up, band_up, q_dn, band_dn))
    ggaps = [num(r[3]) for r in gain if len(r) > 3]
    check(all(a is not None for a in ggaps) and ggaps == sorted(ggaps, reverse=True),
          "TOPG-SORTED", "gainers are not sorted by gap descending")
    dgaps = [num(r[3]) for r in decl if len(r) > 3]
    check(all(a is not None for a in dgaps) and dgaps == sorted(dgaps),
          "TOPD-SORTED", "decliners are not sorted by gap ascending")
    top_tickers = [r[0] for r in gain] + [r[0] for r in decl]
    check(top_tickers == gq_tickers,
          "GQ-MATCHES-TOP", "gap-quality tickers != the headline tables' tickers")

    # ---------------- thin tape: the claim must match the rows ----------------
    # the block is a "### Thin tape" heading and/or a bold stand-alone paragraph
    # ("**Thin tape** — …"); the segment runs to the next level-2 heading either way.
    marks = [m.start() for m in re.finditer(r"###\s*Thin tape|\*\*Thin tape\*\*", text)]
    if marks:
        start = min(marks)
        rest = text[start:]
        # Stop at the next heading of level 2 OR 3: the tail tier is a level-3 section that
        # follows the thin tape, and a block that swallowed it counted 94 rows against a
        # 64-row claim.
        nxt = re.search(r"\n#{2,3} ", rest)
        seg = rest[:nxt.start()] if nxt else rest[:8000]
        trows = []
        for line in seg.split("\n"):
            if line.startswith("|"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if cells and cells[0] not in ("Ticker",) and not set(cells[0]) <= set("-: "):
                    trows.append(cells)
        claim = re.search(r"(\d+)\s+gainers?\s+and\s+(\d+)\s+decliners?\s+qualify", seg)
        if claim:
            cg, cd = int(claim.group(1)), int(claim.group(2))
            published = len(trows)
            of_m = re.search(r"showing\s+(\d+)\s+of\s+(\d+)", seg, re.I)
            if of_m:
                check(published == int(of_m.group(1)), "THIN-N-OF-M",
                      "claims %s of %s, shows %d" % (of_m.group(1), of_m.group(2), published))
            else:
                check(published == cg + cd, "THIN-COMPLETE",
                      "claims %d + %d qualifiers, publishes %d rows" % (cg, cd, published))
        else:
            check(True, "THIN-NO-CLAIM", "no qualifier count claimed")
    else:
        check(False, "THIN-PRESENT", "no thin-tape block found")

    # ---------------- the companion CSV ----------------
    check(header == CSV_HEADER, "CSV-HEADER", "header is %s" % ",".join(header[:4]) + "…")
    check(len({r[0] for r in rows}) == len(rows), "CSV-UNIQUE", "duplicate ticker in the CSV")
    check(all(r[7].strip() for r in rows), "CSV-PRIOR-CLOSE", "a row has an empty prior_close")
    # every row must reproduce its own prior close from its own published price and change:
    # prior_close = round(premarket_close / (1 + premarket_change_pct/100), 4). Deriving from the
    # RAW pull instead leaves rows that do not reconcile (24 of 693 in the 2026-11-09 CSV).
    unrec = []
    for r in rows:
        try:
            pm = float(r[2]); ch = float(r[3]); pc = float(r[7])
        except (ValueError, IndexError):
            continue
        if not pm:
            continue
        derived = pm / (1.0 + ch / 100.0)
        if abs(derived - pc) > 0.0005 + abs(pc) * 1e-6:
            unrec.append("%s (published %.4f, derives %.4f)" % (r[0], pc, derived))
    check(not unrec, "PRIOR-CLOSE-RECONCILES",
          "%d row(s) do not reproduce their own prior close: %s" % (len(unrec), "; ".join(unrec[:4])))
    check(all(r[2].strip() for r in rows), "CSV-PREMARKET", "a row has an empty premarket_close")
    live_blank = all((r[9].strip() == "" and r[10].strip() == "" and r[11].strip() == "") for r in rows)
    market_open = str(fm.get("market_open_at_pull", "")).lower() == "true"
    if market_open:
        check(not live_blank, "CSV-LIVE-PRESENT",
              "market_open_at_pull is true but live_* are blank on every row")
    else:
        check(live_blank, "CSV-LIVE-BLANK-PREOPEN",
              "the pull was pre-open, so live_* must be BLANK on every row (never 0)")
    sc = set(r[15].strip() for r in rows) if rows and len(rows[0]) > 15 else set()
    check(sc in ({"true"}, {"false"}), "CSV-SCREEN-COMPLETE",
          "screen_complete values on the rows: %s" % sorted(sc))
    if fm.get("screen_complete") in ("true", "false") and sc:
        check(fm.get("screen_complete") in sc, "CSV-SCREEN-COMPLETE-MATCHES-FM",
              "front matter says %r, the rows say %s" % (fm.get("screen_complete"), sorted(sc)))
    if fm.get("screen_complete") == "true":
        up, down = num(fm.get("up_3pct")), num(fm.get("down_3pct"))
        if up is not None and down is not None:
            check(len(rows) == int(up + down), "CSV-BAND-COUNT",
                  "up_3pct + down_3pct = %d, the CSV has %d rows" % (int(up + down), len(rows)))

    # ---------------- traceability: the MD's numbers come from the CSV ----------------
    by_tic = {r[0]: r for r in rows}
    # gap-quality gap % vs the CSV's premarket_change_pct
    for r in gq:
        if len(r) < 10:
            continue
        t = r[0]
        if t not in by_tic:
            check(False, "TRACE-IN-CSV", "%s is in the markdown but not the CSV" % t)
            continue
        csv_gap = num(by_tic[t][3])
        md_gap = num(r[2])
        if csv_gap is not None and md_gap is not None:
            check(abs(csv_gap - md_gap) <= 0.011, "TRACE-GAP",
                  "%s: markdown %+.2f%% vs CSV %+.2f%%" % (t, md_gap, csv_gap))

    # ---------------- the tail tier (C7.4: every tail row is in the CSV) ----------------
    tail, _ = table_rows(text, ["Cohort", "Prior close", "Pre-market last", "Gap %", "PM range"])
    check(len(tail) > 0, "TAIL-PRESENT", "the tail tier is missing")
    tail_bad = []
    for r in tail:
        if len(r) < 8:
            tail_bad.append("%s has %d columns" % (r[0], len(r)))
            continue
        if r[1].strip() not in ("gate-fail", "flat-print", "unranked"):
            tail_bad.append("%s carries the cohort %r" % (r[0], r[1]))
        if not r[2].strip() or not r[3].strip():
            tail_bad.append("%s carries an empty level" % r[0])
        if any(w in r[7].lower() for w in SIDE_WORDS) is False:
            tail_bad.append("%s's invalidation carries no side: %r" % (r[0], r[7]))
        if r[0] not in by_tic:
            tail_bad.append("%s is in the tail but not in the CSV" % r[0])
            continue
        cg = num(by_tic[r[0]][3])
        mg = num(r[4])
        if cg is not None and mg is not None and abs(cg - mg) > 0.011:
            tail_bad.append("%s: tail %+.2f%% vs CSV %+.2f%%" % (r[0], mg, cg))
    check(not tail_bad, "TAIL-ROWS", "; ".join(tail_bad[:4]))

    # ---------------- snapshot consistency ----------------
    snap = fm.get("snapshot_et", "")
    if snap:
        stale = re.findall(r"\b(\d{2}:\d{2})\s*ET\b", text)
        others = set(s for s in stale if s != snap)
        # Source health may quote other clocks (a stall time, an open time); the ROWS may not.
        rowclocks = set()
        for r in gain + decl:
            if len(r) > 1:
                rowclocks.add(r[-1].replace(" ET", "").strip())
        check(not (rowclocks - {snap}), "SNAPSHOT-CONSISTENT",
              "row snapshot stamps %s differ from the front matter %s" % (sorted(rowclocks), snap))

    # ---------------- placeholders ----------------
    for ph in PLACEHOLDERS:
        if ph in ("<", ">"):
            continue
        check(ph not in text, "NO-PLACEHOLDER", "the file contains %r" % ph)

    # A SINGLE "?" is a missing number. The one legitimate "?" in this file is the question mark
    # in the gap-quality heading, so that one line is excluded from the scan. Measured
    # 2026-11-19: the builder's front-matter parser rejected the morning brief's own v2 layout
    # (a title and an intro paragraph BEFORE the `---` block) and published "? gainers / ?
    # decliners" and "from ? names to" - and the placeholder list held only "???", so the gate
    # passed an artifact with a hole in it.
    _nonheading = "\n".join(ln for ln in text.split("\n") if "can this gap hold" not in ln)
    check("?" not in _nonheading, "NO-MISSING-NUMBER",
          "the file contains a bare '?' where a published number belongs")

    # ---------------- the gate's verdict and the artifact's own claim ----------------
    # The GATE WINS: if the front matter says the session was open at the pull, the artifact may
    # not claim the opposite. Measured 2026-11-19: the artifact published "These are ISOLATED
    # field defects, not a live session" directly beside `market_open_at_pull: true`.
    if (fm.get("market_open_at_pull") or "").strip().lower() == "true":
        check("not a live session" not in text, "LIVE-SESSION-CONSISTENT",
              "the file calls the session not live while the front matter says it was open")

    # ---------------- the gap's DIRECTION and its verb ----------------
    # A gap-DOWN name that moved toward zero NARROWED its decline. Measured 2026-11-19: SLS
    # published "extended its gap 6.46pp, from -20.61% to -14.15%" - the sentence contradicted
    # the two numbers in it.
    check(re.search(r"extended its gap[^\n]*from -\d", text) is None, "GAP-DIRECTION",
          "a gap-DOWN name is published as having extended its gap")

    # ---------------- the changes count, recomputed from the two CSVs ----------------
    if args.morning_csv:
        mrows = []
        if os.path.exists(args.morning_csv):
            with open(args.morning_csv, newline="", encoding="utf-8") as f:
                mrows = list(csv.DictReader(f))
        if mrows:
            m = {}
            for r in mrows:
                try:
                    m[r["ticker"]] = float(r["gap_pct"])
                except (KeyError, ValueError):
                    pass
            live = {}
            for r in rows:
                g = num(r[3])
                if g is not None:
                    live[r[0]] = g
            both = [t for t in live if t in m]
            moved = [t for t in both if abs(live[t] - m[t]) > 0.2]
            declared = num(fm.get("changes_since_morning", ""))
            check(declared is not None and abs(declared - len(moved)) <= 1,
                  "CHANGES-SINCE-MORNING",
                  "declared %r, recomputed %d" % (fm.get("changes_since_morning"), len(moved)))
            check(len(both) > 0, "CHANGES-BASE",
                  "no name is in both the morning CSV and the refresh CSV")

    # ---------------- reply, when given ----------------
    if args.reply:
        reply = read(args.reply) or ""
        check("push:" in reply, "REPLY-PUSH", "the reply carries no push line")
        check(re.search(r"errors:\s*\d+", reply) is not None, "REPLY-ERRORS",
              "the reply carries no errors line")
        check(re.search(r"\d+\s*min after", reply) is not None, "REPLY-LATENCY",
              "the reply's push line carries no delivery latency")

    report()
    return 1 if any(not ok for ok, _, _ in RESULTS) else 0


def report():
    passed = sum(1 for ok, _, _ in RESULTS if ok)
    failed = [(n, d) for ok, n, d in RESULTS if not ok]
    for ok, name, detail in RESULTS:
        if not ok:
            print("FAIL %-28s %s" % (name, detail))
    print("%d checks, %d passed, %d failed" % (len(RESULTS), passed, len(failed)))
    if failed:
        print("CONTRACT NOT SATISFIED (%s)" % CONTRACT_VERSION)


if __name__ == "__main__":
    sys.exit(main())
