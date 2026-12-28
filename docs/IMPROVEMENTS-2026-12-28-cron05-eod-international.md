# IMPROVEMENTS — cron #05 `eod-international-daily` — 28 December 2026

Four findings from the 2026-12-28 fire. All four are traps that recur on later fires, and the
first two would each have published a **wrong number** rather than a missing one.

Artifact: `international-eod/2026-12-28/` (13 live regions + 3 closed). Gate:
`scripts/intl_assert.py` passes with **0 failures and 0 warnings**.

---

## 1. The prior session is PER REGION — and a skipped US holiday leaves a GAP in the archive

The prior close must be the session the region **last traded**, not "yesterday" and not one global
date. On 2026-12-28 the sixteen markets had **three** different prior sessions:

| Region | Its last session before 28 Dec | Why |
|---|---|---|
| jp | **2026-12-25** | JPX is open on Christmas — the Nikkei printed a 25 Dec session |
| tw, eu-fr, eu-es, eu-nl, eu-be, eu-pt | 2026-12-24 | normal |
| eu-de, eu-it, eu-at, eu-fi, eu-dk, eu-gr | 2026-12-23 | Christmas Eve closure (as on 24 Dec) |

`scripts/build_intl_eod.py` takes **one** `--prior-dir` and **one** `--prior-dates` list, so the
only way to anchor correctly is to **run it once per region** with that region's own prior file and
its own date list — 13 runs, about two minutes. A single global anchor corrupts the venue-collapse
stale-print test silently.

### The trap that cost the most: a skipped US holiday leaves a HOLE in the international archive

Christmas 2026 fell on a Friday, so the **25 December fire was skipped fleet-wide** by the US-holiday
window check. But **JPX and TWSE traded on 25 December** — so Japan's true prior session was a
session that **no artifact in the archive covers**.

The fix is to **rebuild the missing baseline from Yahoo daily bars** and cross-check it against the
scanner's own implied prior close:

- 1,384 Japanese names pulled from `query1.finance.yahoo.com/v8/finance/chart/{sym}`; **1,378 carry
  a 25 December bar**.
- The rebuilt 25 December close was compared with the scanner's implied prior close
  (`close/(1+change/100)`): **1,378 of 1,378 agree**.

**This mattered, and it is measurable.** Anchored on the wrong session (24 December), the
venue-collapse test would have dropped **15 Japanese names** as stale venue prints — among them
Oncera and Eisai. Anchored on the correct session, **0** are dropped. The six names with no Yahoo
25 December bar were checked individually and none is a stale print.

**The rule to write into the spec:** *before trusting the most recent published file as a region's
prior session, check that the region actually traded in that session.* A US-holiday skip suppresses
the international fires too, so the archive's newest international session can be older than the
region's newest session.

### Yahoo needs the sandbox CA cert on this egress

`curl` **without** `--cacert /etc/ssl/certs/agent-identity/sandbox-gateway-ca.crt` returns HTTP
**429 "Too Many Requests"** — a false outage that looks exactly like the source being down. With the
cert it returns 200. The prompt's 3-URL fetch ladder does not mention this, and a run that trusted
the 429 would have published no baseline at all and called it a source failure.

---

## 2. Detecting a closure — the scanner-staleness leg is the cheapest, and it needs no calendar

**A closed market's scanner pull repeats the prior session's close AND change verbatim.** On
2026-12-28, **268 of 268** Australian rows and **520 of 520** Canadian rows were identical in BOTH
fields to the 24 December published file. Comparing the pull against the last published file and
counting rows identical in close *and* change is a one-line test that needs no holiday calendar.

Three Boxing Day closures, each confirmed three ways:

| Region | Venue's own calendar | Constituent bars | Scanner staleness |
|---|---|---|---|
| au | ASX's 2026 calendar: Boxing Day, Monday 28 December, **CLOSED** | BHP.AX, CBA.AX, WES.AX, RIO.AX stop at 24 Dec | 268/268 identical |
| ca | TSX settlement schedule: 28 Dec 2026 **"CLOSED - IN LIEU - BOXING DAY"** | RY.TO, ENB.TO, SHOP.TO, TD.TO stop at 24 Dec | 520/520 identical |
| eu-ie | Euronext calendar: Dublin closed 28 Dec, a substitute for St Stephen's Day/Boxing Day | A5G.IR, BIRG.IR stop at 24 Dec | scanner repeats 24 Dec close and change |

26 December 2026 was a **Saturday**, which is what pushed all three closures to Monday 28 December.
The closure date has to be read off the venue's own calendar — the calendar is where the substitute
holiday lives.

---

## 3. Two corporate-action artefacts, and the detector that finds them

Two published rows carried a change field measured on an **unadjusted price basis**:

| Row | Printed | Implied prior close | Real prior close (Yahoo) | Ratio |
|---|---|---|---|---|
| `EURONEXT:ALHPI` (Hopium S.A.) | **+9,482.61%** | EUR 0.0022 | EUR 0.23 | 100:1 consolidation |
| `TPEX:6870` (Turn Cloud Technology Service) | **-77.50%** | NT$531 | NT$132.75 | 4:1 consolidation |

In both, the day's own **open and range** were consistent with the REAL prior close and inconsistent
with the printed move (Hopium opened EUR0.22 and traded EUR0.22-0.25 all session; Turn Cloud opened
NT$121.50 and closed NT$119.50 against a high of NT$125).

**The detector — a basis-mismatch sweep.** For every written row, compare the implied prior close
(`close/(1+change/100)`) against the prior session's published close and flag anything over **2%**.
It is cheap (one pass over the CSVs) and it catches BOTH causes of a mismatch: contract adjustments
and carry-over rows (whose change field is a stale leftover). On this session it returned 4 rows —
the 2 artefacts above plus 2 carry-overs, which the carry-over rule already handles.

**Below-the-gate rows are NOT in the CSVs**, so the artefact tell cannot be found in the published
files — it has to be checked against the scan file directly.

**A contract-adjustment row stays in its CSV with the source's own field** and is excluded from the
mover table, the no-catalyst table and the headline. It also distorts the **breadth table's
Min/Max**, so the published report carries a footnote under the breadth table naming the two cells,
rather than letting a +9,482% cell read as a market move.

---

## 4. The formatter regression still passes — 16,602 of 16,602 strings byte-for-byte

Re-formatting every numeric string of the **previous** published file (the 24 December artifacts,
12 regions) with the build's own formatters reproduced **16,602 of 16,602** strings exactly. The
international rule remains **4 DECIMALS for prices**
(`("%.4f" % float(x)).rstrip("0").rstrip(".")`), `%.4f` for `change_pct`/`pe_ratio`, and
integers for `market_cap`/`volume`. A plain `%.4g` would render 11,340 as `1.134e+04`.

---

## What the gate did this time

The artifact passes `scripts/intl_assert.py` with **0 failures and 0 warnings**. 3,369 names written
across 13 per-region CSVs, 12 movers published with a sourced driver, 19 in `## No catalyst`, 24
below-gate names, and 3 closed regions (au, ca, eu-ie) recorded in `closed_regions`. The written
row counts land within 1-3% of the 23 December archive in every region, which is the cheapest proof
that the FX conversion direction, the floors and the cap-carrier rule still hold.

The published table also reconciles the way the gate requires: `## Top movers` publishes 12 rows
and `## No catalyst` 19, and every ticker in both exists in its region's CSV — while the
below-the-gate tickers stay **un-backticked**, because `intl_assert.py` only parses a backticked
`VENUE:SYMBOL` token and a below-the-cap-floor name is never in the CSV (Finding 6 of the
2026-12-14 log).
