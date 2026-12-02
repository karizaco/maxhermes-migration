#!/usr/bin/env python3
"""
test_premarket_brief_contract.py — prove the cron #26 brief contract is SATISFIABLE
and that `check_premarket_brief.py` actually catches a breach.

WHY
---
A checker that only ever fails is a checker nobody trusts, and a contract nobody can
satisfy is a contract that gets skipped ("the checker is broken" is how a gate becomes
decoration). This test does both:

  1. builds a synthetic brief + CSV in the shape of the 2026-11-03 artifact — the
     Bottom line, the level columns, the date-independent CSV header, the yesterday
     loop — and requires the checker to exit 0;
  2. then MUTATES that artifact sixteen different ways, one per contract clause, and
     requires the checker to fail EVERY time.

USAGE
    python3 tools/test_premarket_brief_contract.py

EXIT CODES
    0 = the contract is satisfiable and the checker bites on every mutation
    1 = a breach was not caught, or a contract cannot be met
"""
from __future__ import annotations

import csv
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CK = ROOT / "tools" / "check_premarket_brief.py"

CSV_COLUMNS = [
    "ticker", "name", "premarket_last", "premarket_high", "premarket_low",
    "prior_close", "gap_pct", "prior_session_change_pct", "premarket_volume",
    "avg_volume_30d", "pct_of_adv", "market_cap", "sector", "exchange",
    "liquid_screen", "quality_screen", "has_news", "key_level", "invalidation",
    "setup_theme", "setup_published", "guidance_delta_pct",
]

ROWS = [
    # ticker, name, pm_last, pm_high, pm_low, prior_close, gap_pct, sess_chg,
    # pm_vol, adv, pct_adv, cap, sector, exchange, liquid, quality, news,
    # key_level, invalidation, theme, published
    ["AMD", "Advanced Micro Devices", 452.02, 477.77, 450.10, 404.40, 11.78,
     -17.26, 1282734, 23659987, 5.42, 660172878478, "Technology", "NASDAQ",
     "pass", "pass", "yes", "477.77",
     "below 450.10 - the gap filled", "C1 Semis", "yes", "2.30"],
    ["MRVL", "Marvell Technology", 151.32, 156.70, 150.00, 133.55, 13.31,
     -16.43, 1005470, 25582543, 3.93, 117110000496, "Technology", "NASDAQ",
     "pass", "pass", "yes", "156.70",
     "below 150.00 - the gap filled", "C1 Semis", "yes", "n/a"],
    ["INTC", "Intel", 62.20, 63.10, 61.40, 59.97, 3.72, -8.81, 990000,
     25582543, 3.87, 317008000000, "Technology", "NASDAQ", "pass", "pass", "no",
     "59.97", "a trade back to or below 59.97 - the gap filled", "", "no", "n/a"],
    # the tail tier: one gate-failing mover, one printed-but-flat watcher
    ["TAILA", "Tailco Alpha", 11.40, 12.40, 11.20, 12.00, -5.00, 1.20, 50000,
     900000, 5.56, 25000000, "Health Technology", "NASDAQ", "fail", "fail", "no",
     "12.00", "below 11.20", "", "no", "n/a"],
    ["TAILB", "Tailco Bravo", 8.16, 8.20, 7.95, 8.00, 2.00, -0.80, 80000,
     1200000, 6.67, 45000000, "Technology", "NASDAQ", "pass", "fail", "no",
     "8.00", "back to or below 8.00", "", "no", "n/a"],
]

buf = io.StringIO()
w = csv.writer(buf, lineterminator="\n")
w.writerow(CSV_COLUMNS)
for row in ROWS:
    w.writerow(row)
CSV_TEXT = buf.getvalue()

MD = """# Agentic Pre-Market Brief — 2026-11-06 (Friday)

---
date: 2026-11-06
cron: 26-agentic-pre-market-brief
contract: premarket-brief-artifact-v3
fire_time_et: 2026-11-06 08:30
snapshot_et: 08:42
source: TradingView america scanner + MCP-bridge market-recap
status: ok
themes: 1
up_3pct: 1
down_3pct: 1
screen_complete: true
tail_tier: premarket-brief-tail-v1
tail_rows: 2
---

## Bottom line

1. **The one setup** — AMD above 452.02 pre-market, invalidated by a trade back below 450.10.
2. **The one risk** — the 08:30 ET print is the last one before the 09:30 ET cash open, so a gap that fades costs the fill.
3. **The one thing to watch** — 404.40, the prior close: AMD holds above it and the gap is real.

## Yesterday's brief — what happened

Reviewed the **2026-11-05** pre-market brief. "Yesterday's close" is the close of the last
completed regular session (**2026-11-05**); "Today's move" is that session's % change vs its own
prior close.

| Name | Setup (yesterday) | Yesterday's close | Today's move | Thesis held? |
|---|---|---|---|---|
| NVDA | C5 AI complex | 181.60 | -9.26% | BROKE (the level 206.69 was traded through on 2026-11-05) |
| MRVL | C1 Semis | 133.55 | -16.43% | HELD (the level 133.55 held) |

## 1. TL;DR — one theme, clustered

1. **The AI complex sold off again.** **AMD -17.26%** Monday, **MRVL -16.43%**.
2. **The post-open tail is out of reach.** 71% of every session's 20%+ moves happen after the
   open, so this brief cannot name them - it gives you the pre-open setup and the tail it can see.

## 2. Theme clusters

### C1 — Semis

| Ticker | Prior close | Pre-market last | Gap % | PM range | Gap:raise | Key level | Invalidation |
|---|---|---|---|---|---|---|---|
| AMD | 404.40 | 452.02 | +11.78% | 450.10 - 477.77 | 5.1x revenue | 477.77 | below 450.10 - the gap filled |
| MRVL | 133.55 | 151.32 | +13.31% | 150.00 - 156.70 | n/a | 156.70 | below 150.00 - the gap filled |

## 3. Pre-market gaps — top 25 market-wide

| Ticker | Name | Prior close | Pre-market last | Gap % | PM range | Gap:raise | Key level | Invalidation | Pm vol | %ADV | Mkt cap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **MRVL** | Marvell Technology | 133.55 | 151.32 | +13.31% | 150.00 - 156.70 | n/a | 156.70 | below 150.00 - the gap filled | 1,005,470 | 3.9% | 117,110M |

### Tail — the names the gates and the table cap left out

Ranked by |gap| so a name that gapped down and then ran is not filed under losers. A watchlist,
not a second set of setups.

| Ticker | Prior close | Pre-market last | Gap % | PM range | Gap:raise | Key level | Invalidation | Cohort |
|---|---|---|---|---|---|---|---|---|
| TAILA | 12.00 | 11.40 | -5.00% | 11.20 - 12.40 | n/a | 12.00 | below 11.20 | gate-fail |
| TAILB | 8.00 | 8.16 | +2.00% | 7.95 - 8.20 | n/a | 8.00 | back to or below 8.00 | flat-print |

## 4. Top losers — top 10 market-wide

| Ticker | Name | Prior close | Pre-market last | Gap % | PM range | Gap:raise | Key level | Invalidation | Pm vol | %ADV | Mkt cap |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **INTC** | Intel | 59.97 | 62.20 | +3.72% | 61.40 - 63.10 | n/a | 63.10 | below 61.40 - the gap filled | 990,000 | 3.9% | 317,008M |

## 5. StockTwits lead read

| Ticker | Trending | Thesis |
|---|---|---|
| AMD | #3 | the referee tonight |

## 7. Overnight — futures, indices, FX, crypto

SPX futures +0.2%.

## 8. Macro calendar

- 10:00 ET, no major releases.

## 9. Earnings today

Nothing material.

## 10. Source health

- TradingView america scanner: ok
- MCP bridge market-recap: ok
- companion CSV: `daily-briefs/2026-11-06-pre-market.csv` (21 columns, 3 rows)

## 11. Open research queue

- Nothing carried.
"""


def run_checker(md_text: str, csv_text: str) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as td:
        md = os.path.join(td, "b.md")
        csvp = os.path.join(td, "b.csv")
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(md_text)
        with open(csvp, "w", encoding="utf-8") as fh:
            fh.write(csv_text)
        proc = subprocess.run([sys.executable, str(CK), "--md", md, "--csv", csvp],
                              capture_output=True, text=True)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def md_without_bottom_line(text: str) -> str:
    out, skip = [], False
    for ln in text.split("\n"):
        if ln.startswith("## Bottom line"):
            skip = True
            continue
        if skip and ln.startswith("## "):
            skip = False
        if not skip:
            out.append(ln)
    return "\n".join(out)


def md_with_bottom_line_after_tldr(text: str) -> str:
    """Move the whole `## Bottom line` block to just after the `## 1. TL;DR` heading."""
    lines = text.split("\n")
    block, rest, skip = [], [], False
    for ln in lines:
        if ln.startswith("## Bottom line"):
            skip = True
            block.append(ln)
            continue
        if skip:
            if ln.startswith("## "):
                skip = False
            else:
                block.append(ln)
                continue
        rest.append(ln)
    out = []
    for ln in rest:
        out.append(ln)
        if ln.startswith("## 1. TL;DR"):
            out.append("")
            out.extend(block)
            out.append("")
    return "\n".join(out)


MUTATIONS = []


def mutation(name):
    def deco(fn):
        MUTATIONS.append((name, fn))
        return fn
    return deco


@mutation("the Bottom line section is deleted")
def m1(t, c):
    return md_without_bottom_line(t), c


@mutation("the Bottom line has only two lines")
def m2(t, c):
    return t.replace("3. **The one thing to watch** — 404.40, the prior close: AMD holds "
                      "above it and the gap is real.\n", ""), c


@mutation("the Bottom line labels are not the contract's")
def m3(t, c):
    return t.replace("**The one setup**", "**The best idea**"), c


@mutation("the Bottom line sits below the theme TL;DR")
def m4(t, c):
    return md_with_bottom_line_after_tldr(t), c


@mutation("the setup line carries no level and no invalidation")
def m5(t, c):
    return t.replace("1. **The one setup** — AMD above 452.02 pre-market, invalidated by a "
                      "trade back below 450.10.",
                      "1. **The one setup** — AMD is the referee tonight."), c


@mutation("a level column is missing from the theme-cluster table")
def m6(t, c):
    out = []
    for ln in t.split(chr(10)):
        if ln.startswith("| Ticker | Prior close | Pre-market last | Gap % | PM range | Gap:raise | Key level "):
            hdr = ln.replace(" | Gap:raise |", " |")
            out.append(hdr)
            out.append("|" + "---|" * (hdr.count("|") - 1))
            continue
        if ln.startswith("| AMD | 404.40 | 452.02 |"):
            out.append(ln.replace(" | 5.1x revenue |", " |"))
            continue
        if ln.startswith("| MRVL | 133.55 | 151.32 |"):
            out.append(ln.replace(" | n/a |", " |"))
            continue
        out.append(ln)
    return chr(10).join(out), c


@mutation("a published name has an empty invalidation")
def m7(t, c):
    old = (
        "| AMD | 404.40 | 452.02 | +11.78% | 450.10 - 477.77 | 5.1x revenue | 477.77 | below "
        "450.10 - the gap filled |"
    )
    new = (
        "| AMD | 404.40 | 452.02 | +11.78% | 450.10 - 477.77 | 5.1x revenue | 477.77 |  |"
    )
    return t.replace(old, new), c


@mutation("a published gap disagrees with the CSV")
def m8(t, c):
    return t.replace("| AMD | 404.40 | 452.02 | +11.78% |", "| AMD | 404.40 | 452.02 | "
                      "+99.99% |"), c


@mutation("a published name is not in the CSV")
def m9(t, c):
    old = (
        "| MRVL | 133.55 | 151.32 | +13.31% | 150.00 - 156.70 | n/a | 156.70 | below "
        "150.00 - the gap filled |"
    )
    new = (
        "| ZZZZ | 133.55 | 151.32 | +13.31% | 150.00 - 156.70 | n/a | 156.70 | below "
        "150.00 - the gap filled |"
    )
    return t.replace(old, new), c


@mutation("the published Gap:raise ratio disagrees with the CSV guidance delta")
def m_ratio_wrong(t, c):
    # AMD's CSV row carries a +2.30% guidance delta and an 11.78% gap, so the
    # published ratio must be ~5.1x. Publish a number that no arithmetic on the
    # CSV can reproduce - the ratio is DERIVED, so the two cannot disagree.
    return t.replace("| 5.1x revenue |", "| 9.9x revenue |"), c


@mutation("a name with a guidance delta publishes no Gap:raise ratio")
def m_ratio_missing(t, c):
    # The CSV says this name was gapped on a guidance change, so the brief owes
    # the reader the ratio. A blank cell is a silent failure.
    return t.replace("| 5.1x revenue |", "|"), c


@mutation("the CSV header is missing a promised column")
def m10(t, c):
    head = ",".join(CSV_COLUMNS) + "\n"
    return t, c.replace(head, head.replace("key_level,", ""), 1)


@mutation("the CSV header carries a date-named column")
def m11(t, c):
    # appended at the END so the other columns stay aligned — this isolates the
    # date-named-column rule instead of shifting every value.
    lines = c.split("\n")
    out = [lines[0] + ",nov_2_change_pct"]
    for ln in lines[1:]:
        out.append(ln + "," if ln.strip() else ln)
    return t, "\n".join(out)


@mutation("a setup row has an empty key_level")
def m12(t, c):
    lines = c.split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith("AMD,"):
            cells = ln.split(",")
            cells[CSV_COLUMNS.index("key_level")] = ""
            lines[i] = ",".join(cells)
            break
    return t, "\n".join(lines)


@mutation("the yesterday section is missing")
def m13(t, c):
    out, skip = [], False
    for ln in t.split("\n"):
        if ln.startswith("## Yesterday's brief"):
            skip = True
            continue
        if skip and ln.startswith("## "):
            skip = False
        if not skip:
            out.append(ln)
    return "\n".join(out), c


@mutation("the yesterday table has no Thesis held? column")
def m14(t, c):
    return t.replace("| Name | Setup (yesterday) | Yesterday's close | Today's move | "
                      "Thesis held? |",
                      "| Name | Setup (yesterday) | Yesterday's close | Today's move | Note |"), c


@mutation("a yesterday verdict is outside the vocabulary")
def m15(t, c):
    return t.replace("| HELD (the level 133.55 held) |", "| PROBABLY |"), c


@mutation("a published invalidation carries a level but no side")
def m17(t, c):
    lines = c.split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith("AMD,"):
            cells = ln.split(",")
            cells[CSV_COLUMNS.index("invalidation")] = "450.10"
            lines[i] = ",".join(cells)
            break
    return t, "\n".join(lines)


@mutation("the screen's completeness is not published")
def m18(t, c):
    return t.replace("screen_complete: true\n", ""), c


@mutation("a truncated screen whose counts are not called floors")
def m19(t, c):
    return t.replace("screen_complete: true", "screen_complete: false"), c


@mutation("a malformed screen_complete value")
def m20(t, c):
    return t.replace("screen_complete: true", "screen_complete: maybe"), c


@mutation("the contract marker is missing")
def m16(t, c):
    return t.replace("contract: premarket-brief-artifact-v3\n", ""), c


@mutation("the tail capability marker is missing from the front matter")
def m21(t, c):
    return t.replace("tail_tier: premarket-brief-tail-v1\n", ""), c


@mutation("the tail section is deleted")
def m22(t, c):
    out = []
    skip = False
    for ln in t.split("\n"):
        if ln.startswith("### Tail "):
            skip = True
            continue
        if skip and ln.startswith("## "):
            skip = False
        if not skip:
            out.append(ln)
    return "\n".join(out), c


@mutation("the tail table loses its Cohort column")
def m23(t, c):
    old = (
        "| Ticker | Prior close | Pre-market last | Gap % | PM range | Gap:raise | Key level | "
        "Invalidation | Cohort |"
    )
    new = (
        "| Ticker | Prior close | Pre-market last | Gap % | PM range | Gap:raise | Key level | "
        "Invalidation |"
    )
    return t.replace(old, new), c


@mutation("the tail table is ordered by gap, not by |gap|")
def m24(t, c):
    lines = t.split(chr(10))
    ia = [i for i, ln in enumerate(lines) if ln.startswith("| TAILA |")]
    ib = [i for i, ln in enumerate(lines) if ln.startswith("| TAILB |")]
    if ia and ib:
        lines[ia[0]], lines[ib[0]] = lines[ib[0]], lines[ia[0]]
    return chr(10).join(lines), c


@mutation("a tail row's gap disagrees with the companion CSV")
def m25(t, c):
    return t.replace("| TAILB | 8.00 | 8.16 | +2.00% |", "| TAILB | 8.00 | 8.16 | +9.00% |"), c


@mutation("a tail row carries a cohort outside the vocabulary")
def m26(t, c):
    return t.replace("| flat-print |", "| thin-tape |"), c


@mutation("the TL;DR drops the post-open limit")
def m27(t, c):
    return t.replace("2. **The post-open tail is out of reach.** 71% of every session's 20%+ moves "
                      "happen after the\n   open, so this brief cannot name them - it gives you the "
                      "pre-open setup and the tail it can see.\n", ""), c


@mutation("a tail row is not in the companion CSV")
def m28(t, c):
    rows = list(csv.reader(io.StringIO(c)))
    rows = [r for r in rows if r and r[0] != "TAILA"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for r in rows:
        w.writerow(r)
    return t, buf.getvalue()


def main() -> int:
    if not CK.exists():
        print(f"FAIL missing checker: {CK}")
        return 1

    rc, out = run_checker(MD, CSV_TEXT)
    if rc != 0:
        print("FAIL the synthetic compliant artifact does NOT pass the checker:")
        print(out)
        return 1
    print("ok   the synthetic compliant artifact passes the checker")

    # The documented FALLBACK path must satisfy the contract too: a truncated screen that
    # says its counts are floors is honest, and honest must pass.
    honest = (MD.replace("screen_complete: true", "screen_complete: false")
              + "\nThe +/-3% band exceeded the screen's row cap, so the published counts "
                "are FLOORS, not exact counts.\n")
    rc, out = run_checker(honest, CSV_TEXT)
    if rc != 0:
        print("FAIL the documented floor case does NOT pass the checker:")
        print(out)
        return 1
    print("ok   a truncated screen that says its counts are floors passes the checker")

    failures = []
    for name, fn in MUTATIONS:
        m_md, m_csv = fn(MD, CSV_TEXT)
        rc, out = run_checker(m_md, m_csv)
        if rc == 0:
            failures.append(name)
            print(f"  FAIL not caught: {name}")
        else:
            first = ""
            for ln in out.split("\n"):
                if ln.strip().startswith("- ["):
                    first = ln.strip()[:150]
                    break
            print(f"  ok   caught: {name}  -> {first}")

    print()
    if failures:
        print(f"CONTRACT TEST FAILED — {len(failures)} breach(es) not caught:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"CONTRACT TEST OK — the contract is satisfiable and {len(MUTATIONS)} breaches "
          f"were all caught.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
