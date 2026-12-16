# Improvements — cron #02 `asia-pre-market-reactions`

Date: 2026-11-10. Scope: cron #02's skill spec (`cloud-prompts/skills/asia-pre-market-reactions/SKILL.md`),
found while running the 2026-11-10 fire. Both defects are in the **procedure the skill executes**,
so both are fixed in the skill spec — which is fetched at RUN time, so they land on the next fire
with no `cron_update` and no prompt drift.

## 1. The down-leg screener filter silently dropped every loser row

The step-2 snippet built the eight screener calls from ONE template:

```bash
for M in japan taiwan hongkong korea; do
  for D in desc asc; do
     ... "filter":[..., {"left":"change","operation":"greater","right":2}, ...],
         "sort":{"sortBy":"change","sortOrder":"desc"} ...
```

`sortOrder` was the only thing that differed between the legs, and the `change` filter was
`greater`/`2` on **both**. Re-sorting a gainer list ascending does not return losers — it returns
**the same gainers, sorted the other way**. The down leg therefore returned the gainers again and
the brief lost every decliner.

Measured on the 2026-11-10 fire with the corrected filter:

| Market | up leg (`change > 2`) | down leg (`change < -2`) |
|---|---|---|
| Japan | 216 | 28 |
| Taiwan | 79 | 15 |
| Hong Kong | 17 | 6 |
| Korea | 105 | 8 |

The two legs are now built with a matching filter AND a matching sort order (`greater`/`2`+`desc`
versus `less`/`-2`+`asc`), with the trap stated in the skill so the next fire cannot reintroduce it.

## 2. THE JP REGIONAL-PRINT RULE — all 13 regional JP prints were wrong

The skill already said to "resolve every regional JP row (NAG/FSE) against its TSE line", but it
listed only `NAG` and `FSE`, and it did not say what to DO when the two venues disagree.

On 2026-11-10 the Japan scan returned **13 regional-venue rows** (`NAG` ×12, `SAPSE` ×1) and
**every one of them diverged from its TSE line** — some catastrophically:

| Ticker | Regional print | TSE line (correct) |
|---|---|---|
| 4502 Takeda | `SAPSE` **+23.26%** | `TSE` 6,593, **-1.20%** |
| 5333 NGK Corp | `NAG` **-33.40%** | `TSE` **+6.33%** |
| 4063 Shin-Etsu Chemical | `NAG` -3.33% | `TSE` +3.99% |
| 7011 Mitsubishi Heavy | `NAG` -5.23% | `TSE` +2.87% |
| 8306 MUFG | `NAG` +10.83% | `TSE` +2.05% |
| 5802 Sumitomo Electric | `NAG` +13.48% | `TSE` +4.04% |
| 1893 Penta-Ocean | `NAG` -16.26% | `TSE` +7.87% |

The Takeda case is the sharpest: the `SAPSE:4502` print was **byte-identical to the 2026-11-09
artifact** (+23.26% both days) while the TSE line closed -1.20% — a frozen regional quote, not a
live print. It would have taken the top slot of the Japan REACTION tier and displaced the real
headline (Modec +15.86%, an actual earnings release).

Two changes:

1. **`SAPSE` (Sapporo) and `SSEO` (Osaka)** join `NAG`/`FSE` in the drop-and-resolve list, in both
   the drop table and the keep-priority table.
2. **THE JP REGIONAL-PRINT RULE** (new named section) states the resolution procedure: query the
   scanner for the same ticker name (it answers with both venues), **substitute the TSE close and
   change** when a TSE line exists, and **drop the row entirely** when none does. It also states
   that this happens **before** the 15-up/15-down cap, because a bogus +23.26% row otherwise takes
   the top slot and pushes a real mover out of the published set.

## 3. Also carried into the skill (this run)

- The **bridge `previous_close` is one session stale for `^TWII` and `^HSI`** — it would have
  published TAIEX +7.58% and HSI +0.31% instead of +2.52% and +0.44%. The skill already warns
  against it; the 2026-11-10 run measured it again and the artifact's source-health table now
  records it explicitly.
- **Taiwan's TPEX rows need a COMPANY-level twin check, not a ticker-level one.** Six published
  TPEX names (MPI, eMemory, CO-TECH, LandMark, Chunghwa Precision Test, Universal Microwave) were
  each checked by company description across the whole Taiwan universe and have no TWSE twin.
  A ticker-level check alone would have been enough here, but the company-level check is the one
  that is correct, because TWSE and TPEX tickers can differ for the same issuer.

No change was made to the deployed cron prompt.

## 4. The format now front-loads the six items that carry the day (v1.5)

The brief publishes ~100 names a run, and on most days 90+ of them carry no sourced catalyst —
the movers list is breadth, not events. Meanwhile the numbers a reader is most likely to misquote
(limit-locked prints, stale venue prints) were buried in `## Flags`, and the backdrop table
published only a ONE-session move, which on a volatile day inverts the story.

Two changes to the artifact contract:

### `## What matters today` - two lists of three, directly under the TL;DR

- **Top 3 real events** = published rows whose CATALYST cell carries a **sourced,
  company-specific** catalyst (earnings/guidance, buyback or capital action, M&A, a named
  broker action on that company), ranked by `|change %|`. **Never padded**: if fewer than three
  rows are sourced, the artifact says `only <n> sourced catalysts today`. A macro driver (crude,
  the Wall Street tape, a sidecar trigger, a limit-lock cluster) is **not** a company event and
  belongs in the TL;DR or the traps list. Every ticker in the list must already be a published
  row in its country section **with the same percentage** — the block is a pointer, never a
  second source of truth.
- **Top 3 artifact traps** = the published numbers a reader is most likely to quote and be wrong
  about. The test is *"does this change how the HEADLINE is read?"* — a trap that only matters
  to the method stays in `## Flags`. Each entry names the misleading number, why it is wrong, and
  the published number instead.

### `## Market backdrop` gains a 5-session chg column

`| Chg |` is the one-session move; `| 5-session chg |` is `close[-1]` against `close[-6]` of the
same chart fetch — five **sessions**, not five calendar days, so a holiday inside the window
shifts the base bar correctly. If a market returns fewer than 6 bars, the cell prints `n/a` and
the caveat line says so; the cell is never empty and the 1-session move is never substituted.

This is not a cosmetic column. Measured on the 2026-11-10 fire:

| Index | 1-session | 5-session | What the one-day column alone would have said |
|---|---|---|---|
| KOSPI | **+4.39%** | **-7.25%** | strongest market of the four — it was the deepest drawdown |
| Nikkei 225 | **+2.87%** | **-4.16%** | a solid up day — a bounce inside a 4% fall |
| TAIEX | **+2.52%** | **-1.38%** | second strongest — still below the pre-selloff base |
| Hang Seng | **+0.44%** | **+4.38%** | the weakest — the only index actually up over the window |

### Two new machine assertions

Assertion 5 proves the What-matters block exists, carries exactly three items per list, and that
every event ticker is a published row whose percentage matches the country table. Assertion 6
proves the backdrop's 5-session cell is present, non-empty and numeric for all four markets. Both
are the kind of check that a prose summary does not satisfy: they exit non-zero on the first
violation.

The skill is fetched at RUN time, so the next fire picks up the new format with no `cron_update`
and no prompt drift. The deployed cron prompt was not touched.


## 3. The 4-call catalyst cap contradicts the v1.5 sourced-events block

The skill's hard rules say **"Total catalyst calls capped at 4 (one per market)"**. The v1.5
`## What matters today` block says the `Top 3 real events` list may **never be padded with unsourced
rows**, and the machine assertion for that block requires **exactly three items**. A day with only
two sourced catalysts therefore has no legal composition: honour the cap and publish a list that
cannot be filled, or fill it and break the cap.

On the 2026-11-11 fire this was live: four per-market top-REACTION lookups produced **Dai-Dan**,
**ISU Petasys** and (for the trap list) **Holy Stone / Korean Air preferred**, but the third
*company event* the assertion demands — a third sourced, company-specific catalyst — needed one
more lookup (Hamamatsu Photonics, TSE:6965 +14.66%, FY2026 results released 10 Nov 14:30 JST).

**Resolution (in the skill, not the prompt):** the cap now carries one explicit exception — a
single additional lookup is permitted when the sourced-events block cannot otherwise carry three
sourced catalysts, and the run must disclose the deviation in `## Method, source health & caveats`
and in the audit footer's `catalyst_lookups=`. Padding the events list with unsourced rows to stay
inside the cap is worse than one extra lookup. The 2026-11-11 artifact published
`catalyst_lookups=5` and said so in the caveats.

## 4. Tier boundaries must be evaluated on the PUBLISHED (rounded) percentage

`TSE:2222` (Kotobuki Spirits) carries a raw scanner change of `-4.003938299967181`. Tested as a
float, `abs(change) > 4` is **true**, so the row tiers into `JP_REACTION` — while the published
cell reads `-4.00%`, which the reader reads as a NOTABLE name by the skill's own 2-4% band. The
tier and the printed number disagreed.

The skill now requires the threshold test to run on `round(abs(change), 2)`, so the tier always
matches the number that is actually printed. On the 2026-11-11 fire this moved one Japan row from
the REACTION table to NOTABLE one-liners (reactions 74 → 73 of 93 published names).

## 5. Index % conflicts: a stale bridge AND a wrong third-party quote page

The skill already warned that the bridge's `previous_close` is one session stale for `^TWII` and
`^HSI`. Measured again on 2026-11-11, the bridge printed `^TWII` **+6.23%** and `^HSI` **-0.54%**
against the chart bars' **+3.62%** and **-0.98%**.

New in this fire: a **third-party quote page can be wrong too**. Investing.com printed the TAIEX
at **+3.11%** while six same-day Taiwanese sources — Focus Taiwan (CNA), Taiwan News, ETtoday,
NOWnews, FTNN and Capital Futures — all printed the close as **44,257.15** and the move as
**+3.62%** (a 1,545.23-point day, the sixth-largest single-day closing point gain in the index's
history). The chart API was right; the bridge and Investing.com were both wrong, in opposite
directions.

The skill now says what to do when a secondary source disagrees with the chart bars by more than
0.6%: check the close LEVEL against at least two independent same-day press closes before
publishing, publish the chart-derived number, and record the conflict in `## Flags`. A conflict on
a headline index number is a trap the reader will hit — it belongs in `### Top 3 artifact traps`
(the 2026-11-11 artifact published it there), not buried in a caveat.

### A note on the two numbers most likely to be misquoted

The same fire produced the day's best trap material, and it is worth recording what made it
misquotable:

- **Korea's preferred lines.** `KRX:003495` (Korean Air preferred) traded **+24.51% early** and
  closed **-24.77%** at KRW28,700 — a ~49pp intraday reversal after six limit-riding sessions,
  driven by a stake/control contest (Hoban Group reached a 20.69% stake in Hanjin KAL's common)
  and a KRX investment-warning designation that suspended trading on 10 Nov. `KRX:18064K`
  (Hanjin KAL preferred) hit the daily limit early and closed -2.67%. **A preferred line and its
  common line are separate securities** (`KRX:003495` vs `KRX:003490`, `KRX:18064K` vs
  `KRX:180640`) — publishing both is correct, but a reader who adds them up double-counts one
  issuer.
- **Taiwan's limit cluster.** 14 of the 15 published Taiwan gainers closed at or within 0.24pp of
  the +10% TWSE daily cap (only Asia Vital Components, +8.96%, was not limit-locked), and 6 of the
  15 are TPEX listings rather than TWSE primary names. The percentage is the exchange's limit
  price, not an independent re-rating.

Both are published as `### Top 3 artifact traps` with the published number stated, so a reader
who quotes the headline has the trap in front of them.

---

All three findings are in the **procedure the skill executes**, so they are fixed in the skill
spec — which is fetched at RUN time, so they land on the next fire with no `cron_update` and no
prompt drift. The deployed cron prompt was not touched.

## 2026-11-13 — the scanner's `country` filter silently truncated two markets

**Symptom.** The step-2 screener body carried `{"left":"country","operation":"equal","right":"<Country>"}`.
Measured on the 2026-11-13 fire: with the filter, Korea returned **0 rows** (totalCount 0) and
Hong Kong returned **1 row**; without it, Korea returned 32 + 29 rows and Hong Kong 10 + 174.
Japan (90 + 57) and Taiwan (71 + 11) were identical either way.

**Why it matters.** The filter is a no-op on two markets and a silent truncation on the other
two, and both kinds return HTTP 200 — so nothing errors. A zero-row Korea leg is
indistinguishable from "the market did not trade", which is precisely the false-closure failure
the date-provenance detector (index session date, Test A) was built to prevent: had Test A not
been run first, the brief would have published a Korea holiday on a trading day.

**Fix.** The `country` filter is removed from the step-2 body; the per-country endpoint already
scopes the market. Fixed in the skill spec (run-time fetched), so the next fire picks it up with
no `cron_update`.

**Second defect, same run.** `tv_scan.py pull --names` truncated the venue-resolution pull:
13 requested JP tickers came back as 18 rows against totalCount 27, and 4 names never came back
at all, so a missing TSE line looked like a missing security. The skill now resolves venue rows
with a wide-range `in_range` body (`{"left":"name","operation":"in_range","right":[...]}` with
`range` at or above the row count): 27/27 rows for the 13 JP tickers, 15/15 for the TW TPEX
names, 22/22 for the HK currency set.

**Coverage gap recorded (not a source failure).** Four large Hong Kong names — Tencent (80700),
Lenovo (80992), Geely (80175) and China Resources Beer (80291) — exist in the scanner only as
CNY counters, and no HKEX HKD twin exists for them. The contract drops non-HKD rows, so these
names cannot be published at all; press puts Tencent at about -3% and Lenovo at -6.33%. The
2026-11-13 artifact states the gap rather than substituting the CNY print.

---

## 2026-11-16 — Korea's preferred lines are a second venue artifact, and Taiwan's limit lock is a cluster

Measured on the 2026-11-16 fire (Asia session 2026-11-16, all four markets open and fresh:
JP/TW/HK/KR archive-compare all `fresh`).

### 1. A Korean preferred line took the top slot with the opposite sign to its common twin

`KRX:18064K` (HANJIN KAL Corp. Preferred) printed **-17.86%** while the same issuer's common
line `KRX:180640` closed **+5.90%** in the same session. The scanner attaches the **common line's
market cap to both rows** (13,555,243,583,679 KRW on each), so nothing in the payload marks one as
a different share class — the only structural signal is the ticker suffix (`K` = preferred, `R` =
2nd preferred, `U` = 3rd preferred) and the shared `description`.

This is the Korean twin of the Japan regional-print rule that the skill already carries, and it is
**not** covered by it: the JP rule resolves a row whose `exchange` is wrong, while this row's
`exchange` is correct (`KRX`) and only the **share class** is wrong.

**Effect on the brief.** The preferred row is the largest absolute move in the Korea section, so it
takes the headline slot and pushes the largest genuine common-line move (`KRX:319660` PSK -14.01%)
down the tier, where it is far less likely to be read. The 2026-11-16 artifact publishes both and
flags the pair explicitly in `## What matters today` -> *Top 3 artifact traps* and in `## Flags`,
so no wrong number was published — but the tiering was decided by an artifact row.

**Proposed skill rule (mirrors THE JP REGIONAL-PRINT RULE, resolve-and-drop, no new published
field).** For every KRX row whose ticker carries a preferred suffix (`K` / `R` / `U`) **or** whose
`description` matches another KRX row in the same scan, resolve against the **common line**:

1. If a common line exists (no preferred suffix), publish the common line's close and change and
   drop the preferred row.
2. If no common line exists, publish the preferred row but tag it as a preferred line in the
   catalyst/notes cell.

Resolve this **before** the 15-up/15-down cap, for the same reason the JP rule is: a bogus row
otherwise takes the top slot. A `description`-based match is the more robust test than the suffix
alone (it also catches preferred lines whose suffix the scanner renders differently).

### 2. Taiwan's decliners were all limit-locked, and nothing tagged them

Taiwan's daily limit is +/-10%. On 2026-11-16 **15 of the 15 published Taiwan decliners closed
between -9.96% and -10.00%** — the entire down leg was locked at the floor — and the up leg held
only 3 names (+3.97%, +3.08%, +2.42%). Eight of the 18 Taiwan rows are therefore mechanical
prints of the limit, not measured moves.

The skill mentions "Taiwan's +10% cluster" only as an example of a *trap to pick by hand* (the
`Top 3 artifact traps` selection rule). There is **no detection rule**, so a future fire can
publish a limit-locked row as a normal mover, and the reader sees "-10.00%" as a precise
measurement when it is the exchange's floor.

**Proposed skill rule (a mechanical tag, not a filter).** A Taiwan row whose published (rounded,
2dp) change is exactly -10.00% (or +10.00%) is a **limit lock**: tag it `TW_LIMIT_LOCK` in the
notes cell and say so in the caveat line. Do **not** filter it out — the limit lock is itself the
information, and the TAIEX level is what the reader should use for the day's magnitude.

### 3. TradingEconomics printed a Taiwan index on the wrong basis

TradingEconomics showed a 16 Nov Taiwan figure of **42,175.72 (+1.35%)** under the label
`TSI` (Taiwan Stock Index), against the TAIEX's own close of **41,040.08 (-6.03%)**. The two are
different index families and the TradingEconomics number is internally inconsistent with the same
day's open (43,512.42 per CNA).

The chart-derived TAIEX close survived a four-source same-day cross-check: open 43,512.42 (CNA),
intraday low 42,211.49 (UDN), 41,868.67 / -4.14% at 11:19 Taipei time (Cnyes), and a close below
42,000 with more than 1,900 points lost (Economic Daily). The chart number is the one published,
and the conflict is recorded in `## Flags`. **Recorded because the conflict is a trap the reader
can hit** — the skill's rule (cross-check the close LEVEL against two independent same-day press
closes before publishing a contested index number) is what caught it, not the row data.

### Other confirmed-this-run behaviour (no change needed)

- **JP regional-print rule fired at full strength, again.** All 16 Japan regional rows (NAG / FSE /
  SAPSE) diverged from their TSE line: Takeda `SAPSE` **+23.26%** against `TSE` **+0.16%** (the
  same frozen print as the 2026-11-10 and 2026-11-13 artifacts), `NAG` 8601 +21.03% against `TSE`
  +0.25%, `NAG` 5333 -33.40% against `TSE` -5.39% (a sign flip), `FSE` 7011 -9.28% against `TSE`
  -0.70%. Six of the regional tickers had a TSE line of |change| >= 2% and were re-substituted;
  the other ten dropped entirely because their TSE line is sub-2%. **Every regional row was wrong
  again** — the rule is not optional.
- **The HK CNY-counter gap persisted and widened**: 8 HK names (Tencent, Lenovo, Geely, China
  Resources Beer, Meituan, JD Health, Li Ning, Kuaishou) came back CNY-only with no HKD twin, so
  they remain unpublishable. All 8 were dropped; the gap is disclosed in `## Flags`.
- **The 8-screener-leg merge assertion earned its keep.** All 8 legs returned rows == totalCount
  (JP 76/142, TW 3/150, HK 47/111, KR 19/71) against `range` = 20,000. The up/down asymmetry
  (TW 3 gainers vs 150 decliners) is a genuine session, not a truncation — a zero-row Korea leg
  would have been the red flag instead.
### 4. The skill's six assertions do NOT check the per-country ordering — a real defect slips through all of them

Found on the 2026-11-16 fire while composing the brief. The generator selected each country's
rows as `up[:15] + dn[:15]` and rendered the REACTION table in that order, i.e. **all the
gainers first, then all the decliners**, instead of the skill's *Output ordering* rule:

> Inside each country, sort every row by `|change %|` descending — the REACTION table first, then
> the NOTABLE one-liners, which together form one continuous descending stream.

The published Japan table came out as `+16.84, +9.66, +9.15, ... +4.36, -14.40, -13.86, ...`
instead of `+16.84, -14.40, -13.86, ... +9.66, ...`. **All six of the skill's pre-publish
assertions passed on the wrong body**: assertion 1 (name uniqueness) passed because the names were
unique, assertion 3 (catalyst cell) passed because every row had a cell, assertion 5 (What-matters
percentages) passed because the three event rows matched their table rows, and assertion 6
(backdrop) is unrelated. Nothing in the skill measures order.

The defect was caught by re-reading the composed reply, not by the assertions. The artifact was
rebuilt and re-pushed before delivery; the shipped file is correctly ordered.

**Proposed assertion (cheap, and it closes a whole class of defect):**

```bash
# 7 - every country section is ONE continuous descending |change %| stream.
python3 - /workspace/_asia_body.md <<'PY'
import re, sys
body = open(sys.argv[1], encoding="utf-8").read()
heads = list(re.finditer(r"^## (Japan|Korea|Taiwan|Hong Kong)[^\n]*$", body, re.M))
for m in heads:
    nxt = re.search(r"^## ", body[m.end():], re.M)      # ANY h2 ends the country block
    end = m.end() + (nxt.start() if nxt else len(body) - m.end())
    blk = body[m.start():end]
    pcts = []
    for ln in blk.splitlines():
        ln = ln.strip()
        if ln.startswith("|"):
            if re.fullmatch(r"\|[\s\-:|]+\|?", ln): continue
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if len(cells) < 4: continue
            mm = re.search(r"([+-]\d+\.\d+)%", cells[3])
            if mm: pcts.append(abs(float(mm.group(1))))
        elif ln.startswith("- "):
            mm = re.search(r"([+-]\d+\.\d+)%", ln)
            if mm: pcts.append(abs(float(mm.group(1))))
    bad = [(pcts[j-1], pcts[j]) for j in range(1, len(pcts)) if pcts[j-1] < pcts[j]]
    assert not bad, "%s is not sorted by |change %%| desc: %s" % (m.group(1), bad)
print("SORT-ORDER ASSERTION OK")
PY
```

Two traps in writing it, both hit on this run:

1. **The block must end at the NEXT `## ` heading of any kind, not at the next country heading.**
   The last country section runs to the end of the file, so a country-only slicer sweeps in
   `## Flags` and `## Method, source health & caveats` — and every prose percentage in those
   sections ("-23.26%", "-17.86%", "+1.35%") then reads as an ordering violation. The skill's
   assertion 1 already uses the correct `^## ` slicer; copy it.
2. **Take the move percentage, not any percentage.** A catalyst cell legitimately contains other
   percentages ("H1 net income +63.4% YoY", "SOX -3.43% Fri"), so a naive
   `re.findall(r"([+-]\d+\.\d+)%", ln)` picks them up and reports false violations. Read the
   published `Chg` cell (column 4 of the country table) or the percentage immediately after the
   ticker on a one-liner, and nothing else.

**Also note for the chat reply**: the reply's country blocks need the same check, and the same two
traps apply. The reply additionally carries catalyst text inline, so the ticker-anchored regex
(`^- [A-Z]+:[0-9A-Z]+ ([+-]\d+\.\d+)%` with `re.M`) is the right one there.

**Root cause worth recording:** the skill says "sort by `|change %|` descending" in prose but its
procedure snippet builds the per-market list as two direction-sorted legs (up and down), which is
an invitation to concatenate rather than merge. The selection cap (15 up + 15 down) and the
presentation order (one descending stream) are two different operations, and the snippet only
shows the first.

---

Date: 2026-11-19. Scope: cron #02's skill spec (`cloud-prompts/skills/asia-pre-market-reactions/SKILL.md`),
found while running the 2026-11-19 fire. The defect is in the **data the skill publishes**, so it is
fixed in the skill spec, which is fetched at RUN time — the change lands on the next fire with no
`cron_update` and no prompt drift.

## The Hong Kong corporate-action (ex-date) artefact is a CLASS, not an incident

On 2026-11-18 one Hong Kong row printed a fake crash (`HKEX:2331` Li Ning **-20.21%** against a
real move of **-3.22%**). On 2026-11-19 there were **two**, and they were the two largest numbers
in the artifact:

| Row | Raw scanner | Real move | Action |
|---|---|---|---|
| `HKEX:6656` Sigenergy | **-65.80%** | **+2.60%** | 20-for-10 capitalisation issue, ex-entitlement 19 Nov |
| `HKEX:659` CTF Services | **-18.58%** | **-6.93%** | HK$0.33 final dividend + 1-for-10 bonus issue, ex-all 19 Nov |

**Three artefact rows in two consecutive sessions.** The cause is mechanical: the scanner's
`change` is computed off the **unadjusted** prior close, so on an ex-date it manufactures a crash
that is larger than anything else on the board. Because the artefact numbers sit at the top of the
Hong Kong board, they displace the real movers and become the numbers a reader quotes.

### The adjustment formulas (HKEX participant circular's own text)

- bonus issue only: `Adjusted Previous Closing Price = (C x Y) / (X + Y)`
- dividend AND bonus: `Adjusted = ((C - D) x Y) / (X + Y)` with `D` = dividend per share
- the published move is `(close_today / Adjusted - 1)`

Measured on 2026-11-19: Sigenergy `C`=205.40, `D`=0, 20-for-10 -> `Adjusted` = 68.47, close 70.25 ->
**+2.60%**. CTF Services `C`=8.745, `D`=0.33, 1-for-10 -> `Adjusted` = 7.65, close 7.12 ->
**-6.93%**.

### The register cannot be fetched — where the answer actually comes from

The HKEX participant circular PDFs (`.../SEHK/2026/SMD2026189_e.pdf`) are **not reachable from this
egress**: `curl` returns an HTML block page and `web_fetch` returns "file load failed". A systematic
register screen is therefore impossible here, and pretending otherwise would be the defect. Three
things still resolve the ex-date:

1. **A press lookup naming the company and the session date** surfaces the circular's subject line
   (its text is indexed) together with the adjustment.
2. **Yahoo's quote already uses the ADJUSTED previous close** — its `previous close` and percentage
   reconcile the adjusted move. FT's `Previous close` is the **unadjusted** one (205.40 for
   Sigenergy), so FT reproduces the artefact rather than the truth.
3. **etnet prints the move against the ADJUSTED base** (Sigenergy: "Nominal 70.250 +1.783
   (+2.604%)") while the scanner prints the unadjusted percentage. When they disagree, **etnet and
   Yahoo are right**.

### What landed in the skill spec

1. A new rule section, *THE HK CORPORATE-ACTION (EX-DATE) RULE*, with the formulas, the
   discovery path, and the ordering: **correct BEFORE the 15-per-direction cap** — a corrected row
   can leave the board entirely, and Sigenergy does.
2. A new hard rule: *never publish an unadjusted corporate-action percentage*; the raw value goes
   to `## Flags`.
3. A new machine assertion **7**: every published Hong Kong row with `|Chg| >= 15%` must carry a
   corporate-action note or an explicit "not covered by the Hong Kong corporate-action screen"
   note. It is **not vacuous** — on 2026-11-19 it covers `HKEX:9903` -17.45%, and the assertion
   fails loudly if no row ever reaches the threshold.
4. Every run now discloses that **Japan, Taiwan and Korea rows are not screened for ex-dividend
   at all** — the 2026-11-18 run disclosed the same gap for three of the four markets.

### A trap worth recording

The etnet and Yahoo quotes disagree with the scanner by 20-60 percentage points on the SAME row
(Sigenergy: etnet +2.60%, scanner -65.80%). That is not a source conflict to be papered over — it
is the signal. When a third-party quote disagrees with the scanner by that much on one Hong Kong
name, check the ex-date before concluding anything about the company.


## 2026-12-16 — the scanner's `change` filter served a ONE-SESSION-STALE cache

Found on the 2026-12-16 06:30 ET fire (session 2026-12-16). The brief that shipped was correct,
but only because the defect was caught before publishing. Every other routine that puts
`change` into a scanner body has the same exposure.

### 1. What the defect is

The step-2 screener body filtered on `change` (`change > 2` / `change < -2`). Measured on
the 2026-12-16 fire, that filtered body returned the **2026-12-15 session** — the previous day —
for all four markets. The identical body with the `change` filter removed returned the
just-closed 2026-12-16 session.

The routine's own archive compare (Test B) settles it without any judgement call:

| Market | change-filtered pull | unfiltered pull |
|---|---|---|
| Japan | `stale` — 29/29 rows unchanged, top-5 5/5 | `fresh` — 0/29 unchanged, top-5 0/5 |
| Taiwan | `stale` — 21/21 rows unchanged, top-5 5/5 | `fresh` — 0/21 unchanged, top-5 0/5 |
| Hong Kong | `stale` — 30/30 rows unchanged, top-5 5/5 | `fresh` — 0/30 unchanged, top-5 0/5 |
| Korea | `stale` — 27/27 rows unchanged, top-5 5/5 | `fresh` — 0/27 unchanged, top-5 0/5 |

100% of yesterday's published rows came back, unchanged, from a pull that was supposed to be
today's. That is a **silent** failure: no error, no truncation warning, plausible-looking
numbers.

### 2. The independent confirmation

Yahoo's per-ticker daily bars were pulled for 19 anchors across the four markets. Every
change-filtered row that Yahoo could be compared against was the **prior** day's close and move
(4004.T close 13,945 = 15 Dec; 2492.TW close 212.5 = 15 Dec; 064350.KS close 69,000 = 15 Dec),
and every unfiltered row matched Yahoo's **2026-12-16** bar exactly (4004.T 14,075 +0.93%;
2492.TW 219.00 +3.06%; 064350.KS 68,100 −1.30%; 12 of 19 matched on close **and** percentage).
The three unfiltered anchors that did not match were precisely the Japanese regional-venue rows
that the JP regional rule discards.

### 3. A second stale-snapshot trap, in Yahoo's index series

Yahoo's chart API returned a **null daily bar for 2026-12-15** on all four index symbols
(^N225, ^TWII, ^HSI, ^KS11), while the same fetch was fine for 21 other sessions and for the
per-ticker series. The one-session index change therefore cannot be read from the chart's own
bars: it comes from the MCP bridge's `previous_close` (58,198.21 / 36,102.06 / 22,126.36 /
5,010.04) cross-checked against same-day press closes. The five-session column
(close[-1] vs close[-6], base 2026-12-09) is unaffected — the null bar still occupies its slot.

### 4. The JP regional-print rule, re-confirmed at full strength

All **21** regional Japanese rows diverged from their TSE line, including four that would have
taken a top slot on the raw print: Niterra `NAG:5334` −21.83% against TSE +0.37%; Mitsubishi
Heavy `SAPSE:7011` −22.68% against TSE +0.66%; 77 Bank `SAPSE:8341` −22.90% against TSE
−1.02%; J. Front Retailing `NAG:3086` +19.27% against TSE −2.96%. The rule worked exactly as
written; it is now recorded with the stronger 21-of-21 count.

### 5. A gap in the Hong Kong universe, disclosed rather than hidden

The two largest Hong Kong moves of the session — **GCL TECH (03800) −25.25%** (a regulatory
probe disclosed by its A-share affiliates) and **WENGE AI (01956) +37.94%** — fall outside the
routine's universe, because the floor is a local price of 5 (GCL TECH closed at HK$0.370 on
HKD 747m of turnover) and a US$2bn market cap. The floor's stated rationale — that a price
below 5 is "a sub-penny OTC ADR or a delisted shell" — is simply false for a Hong Kong penny
stock, so the gap is a real one and is now **disclosed in the brief** (a labelled note in the
Hong Kong section, a Flags line, and a line in the chat reply) rather than left implicit.

### What landed in the skill spec

1. **Step 2 now pulls ONE call per market with no `change` filter** (4 calls, not 8) and the
   ±2% screen is applied **client-side** to the unfiltered pull, which is sorted by change
   descending so the gainers are at the head and the decliners at the tail.
2. A prominent warning in the step-2 snippet itself, with the measured numbers, so the filter
   cannot be re-added to "save a sort".
3. The merge block became a **check block** that asserts rows == totalCount and then counts the
   movers client-side, so the completeness assertion survives the change of pull shape.
4. **The archive compare is now stated as a PRE-PUBLISH gate**, not only a detector: a `stale`
   verdict on any market means "re-pull and publish nothing".
5. A **v1.9 change-history entry** recording the defect, the evidence and the Yahoo null-bar
   finding.
6. The universe note now says one call per market in the Cloud runtime, and states that the
   `mcp__tradingview__screen_stocks` names do not exist there.
