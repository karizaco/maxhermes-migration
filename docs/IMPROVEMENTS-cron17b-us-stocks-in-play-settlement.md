# IMPROVEMENTS — cron #17b `us-stocks-in-play-settlement`

Findings from the **2026-12-03** fire (the 17:10 ET settlement pass, session `2026-12-03`).
Three defects, all found by that fire and all fixed at the source, so the next fire
inherits them with **no `cron_update` and no prompt drift**.

**Scope:** cron #17b (`us-stocks-in-play-settlement`), the 17:10 ET settled-volume
correction to the 15:50 ET pre-close board. The engine is
`tools/preclose_settled.py` (marker `PRECLOSE_SETTLED_V1`) and the shared push helper
is `cloud-prompts/_shared/push_artifact.sh` — both fetched at RUN time.

---

## 1. The push subject lost the routine's name AND its number (fixed)

### The finding

`push_artifact.sh` derives the commit subject from a **path table**, and the table had
**no row for the settlement artifact**: `us-stocks-in-play/*` is cron **#17**, and
nothing matched `us-stocks-in-play/*-settled.md`. So this slot's commits were titled

```
cron 17 us-stocks-in-play 2026-12-03
```

This is worse than the #15b case that was fixed on 2026-11-16 (commit `356322cf`), which
lost only the NAME. **Here the NUMBER is wrong too**, and that is the part that matters:

- `tools/auditor_roster_check.py` treats the routine id as the leading alphanumeric token
  — *"`15` and `15b` are two routines, `26` and `26b` are two routines, `92a` and `92b`
  are two routines"* — and `17b` is its own row in cron #90's STEP 4 roster table.
- Cron #90's **near-miss triage** greps `cron (#)?$NN ` against the routine's OWN id. A
  commit titled `cron 17 ` is **attributed to #17, not to #17b** — so if the 17b artifact
  were ever missing, the auditor would look for a `cron 17b ` commit, find none, and
  report *"the routine genuinely did not deliver"* for a slot that had in fact pushed.
  It would also mis-attribute #17b's own push to the pre-close slot.
- The two commits are **indistinguishable in the log**: the 15:50 board and the 17:10
  correction both read `cron 17 us-stocks-in-play <date>`.

### The fix — one additive row, ordered before the generic one

```
us-stocks-in-play/*-settled.md) _NN=17b; _NM=us-stocks-in-play-settlement ;;
us-stocks-in-play/*) _NN=17; _NM=us-stocks-in-play ;;
```

The glob **requires the path to end in `-settled.md`**, so it cannot match #17's two
artifacts (`<date>.md` and `<date>-open.md`) and changes no other routine's subject. The
row must sit **above** the generic one: the table is a first-match-wins `case`, so
`us-stocks-in-play/*` would otherwise swallow the settled path first. The shared script is
fetched at run time, so the next fire writes `cron 17b us-stocks-in-play-settlement <date>`.

**Verified on the 2026-12-03 fire:** the first push of the corrected artifact was titled
`cron 17 us-stocks-in-play 2026-12-03` (the defect, above). With the row in place the
derived subject is `cron 17b us-stocks-in-play-settlement 2026-12-03`, which is what
cron #90's `cron (#)?17b ` triage greps for.

---

## 2. A class-share ticker was silently DROPPED from the settled counts (fixed)

### The finding

The board carries a class-share ticker with a **dot** (`BF.B`, `HEI.A`), and Yahoo serves
the same instrument with a **dash** (`BF-B`, `HEI-A`). The settlement engine pulled the raw
ticker, so Yahoo answered `SYMBOL_MISSING` and `settled_volume_from_yahoo()` returned
`None` — **without any error**. The name then fell through the `if not s: continue` in
`reconcile()` and was **dropped from the tier counts entirely**.

Measured on the 2026-12-03 fire: **972 of 974 volume-tier names settled**, against **975
published names**. The engine's own summary line printed `settled_names: 972` beside
`board_rows: 975` and nothing flagged the 3-name gap — a count that is short, published as
if it were complete. The two lost names were `BF.B` (published `RVol` 2.00) and `HEI.A`
(1.52); both are `TECH_WATCH` on the published board, so the counts were wrong in the tier
that carries the book.

The pre-close board had already **disclosed** these two as special: *"Three trigger-set
names carry no Yahoo bar at all - AGM.A, BF.B and HEI.A, all class-share listings. BF.B
and HEI.A were priced from Nasdaq's official 4:00 PM close"*. The settlement pass read the
board's rows but re-pulled Yahoo itself, and hit the same wall without the same disclosure.

### The fix — retry the dashed form on a MISSING symbol

`settled_volume_from_yahoo()` now pulls the raw ticker, and **only on `SYMBOL_MISSING`**
retries the dashed form, so the extra request is paid only by the names that need it:

```python
if kind == "SYMBOL_MISSING" and "." in sym:
    alt = sym.replace(".", "-")
    ...
```

**Verified on the 2026-12-03 fire with the patched engine:** `settled_names: 975` of
`board_rows: 975` — the full board settles, and the settled counts are
**24 / 7 / 494 / 449 / 1** against the published **23 / 8 / 441 / 502 / 1**.

---

## 3. A Tier C name was PROMOTED by the settled volume (fixed)

### The finding

Tier C on the pre-close board is a **structural down-rank** — *"a near-offer, a standing
cash price and a split-driven print are a deal watch, not a momentum chase"* — so it is
**not decided by RVol**. But the settlement engine's `tier_for()` had no Tier C branch: a
Tier C row carrying a catalyst fell into the Soft-A branch and was **re-tiered out of C**.

On the 2026-12-03 fire the affected name was `RETO` (a twenty-to-one share consolidation
whose print is a corporate-action artifact). The engine's rule returned **`SOFT_A`** for a
row the board had deliberately down-ranked. It did not reach the published counts only
because the fire held Tier C out of the volume ladder by hand — **a hand-step the engine
does not perform**, so the next fire would have published it.

### The fix — Tier C is not a volume tier

`tier_for()` now returns `"C"` for a row whose published tier is C, before any volume or
catalyst logic. A down-rank must not be **promoted** by a volume re-read — the same
one-sidedness the AT-GATE band obeys, applied to the tier that the volume never set.

**Verified:** the patched engine's counts carry `C: 1`, and `RETO` stays in Tier C.

### Regression tests added

`preclose_settled.py selftest` gained two cases (the suite now runs 12, all passing):
*a Tier C name stays Tier C on the settled volume*, and *a Tier C name with a high RVol is
still Tier C*. The dotted-ticker retry is an I/O path, so it is covered by the end-to-end
check below rather than by the offline suite.

---

## 4. What the corrected engine now produces (end-to-end, 2026-12-03)

Run unmodified against the published `2026-12-03-candidates.csv` with the board-derived
catalyst map:

```
settled_names: 975   board_rows: 975
tier_counts_settled: A 24, SOFT_A 7, TECH_WATCH 494, B 449, C 1
changed: 54          (53 Tier B -> TECH_WATCH, 1 Soft-A -> Tier A)
```

This **independently reproduces the published artifact's** tier counts and the full set of
54 changed names (both sets compared name-by-name: identical).

---

## 5. A note for the next fire: the 15:50 board's CLOSE was not always the auction print

Not a defect in this slot's code — a finding about the **pre-close** board, recorded here
because this slot measured it and the numbers appear in the published artifact.

The pre-close board states its close is settled. On **84 of 975 names** the settled close
differs from the board's published close by **more than 0.2%** (max `CECO` −3.58%); the
median drift is 0.0000%, so it is a tail, not a systemic error. The mechanism is visible in
the intraday series: the settled daily bar carries the **16:00 closing-auction print** and
the board's published close equals the **15:59 continuous print** on 6 of 8 sampled names;
on the largest drift (`CECO`) the board's close does not appear near the close at all — it
matches a **mid-session** print, which is what a daily bar still consolidating the close
field looks like.

**It changes no tier** — the tier rule reads `RVol` and the catalyst, never the price — and
it flips the sign of **no** published move (0 names). But the board's *"the close is a
settled print"* claim is not true for those 84 names, so the **pre-close** board is the
right place to fix it, and this slot leaves that board untouched by design.

---

## 6. Still open (not changed from inside a fire)

- **The pre-close board's close claim.** Finding 5 wants the 15:50 board to either take
  the 16:00 auction print explicitly or stop calling the close settled. That is the
  pre-close slot's contract, and it wants a measured change with both boards re-checked.
- **The board's AT-GATE headline is one off.** The 2026-12-03 board's front matter says
  *"172 of the 975 published names sit within 20% below a tier gate"*, but its own
  breakdown (168 Tier B + 3 Soft-A) sums to **171**; the extra name is the Tier C row
  `RETO`, whose gate status is `tier_c` — a structural down-rank, not a volume gate. The
  settlement artifact resolves **171** AT-GATE names (42 moved, 129 held) and says so.

---

## 7. Findings from the 2026-12-04 fire (session `2026-12-04`)

Four findings from the **2026-12-04 17:10 ET** fire. None of them is a defect in the engine -
the engine settled **928 of 928 published names with 0 failures** - and each one is recorded
here because it is a property of the DATA or of the board's own front matter that the next fire
has to handle the same way.

### 7a. The board's AT-GATE headline is inflated by its Tier C rows (again)

The 2026-12-03 fire recorded this as open (section 6, last bullet). It **recururred on
2026-12-04**, which makes it a board-side defect rather than a one-off:

| | board front-matter headline | the board's own breakdown | volume gates |
|---|---|---|---|
| 2026-12-03 | *172 of the 975 published names* | 168 Tier B + 3 Soft-A = 171 | 171 |
| 2026-12-04 | *187 of the 928 published names* | 183 Tier B + 2 Soft-A = 185 | 185 |

In both cases the headline counts the **Tier C rows** (`RETO` on 12-03; `RACC` and `BDJ` on
12-04), whose gate status is `tier_c` - a structural down-rank, not a volume gate. The
settlement artifact resolves the **volume** gates and says so: **185 AT-GATE names on 2026-12-04,
52 moved and 133 held**.

**This still wants a change in the PRE-CLOSE slot** (the board owns the headline): it should
count the volume gates and name the Tier C rows separately. A reader who takes the headline as
the AT-GATE count is off by the number of Tier C names.

### 7b. The volume understatement is NOT strictly one-sided

The artifact's own argument - and the engine's docstring - rest on a **one-sided** premise: a
consolidating auction only ADDS volume, so a published `RVol` can only be revised UP. On
2026-12-04, **4 of 928 names came in LOWER**:

| Ticker | Published volume | Settled volume | Move | Tier effect |
|---|---|---|---|---|
| `CHPS` | 90,918 | 90,788 | -0.14% | none |
| `FDIG` | 95,462 | 95,289 | -0.18% | none |
| `DRNZ` | 187,841 | 187,296 | -0.29% | none |
| `TTEQ` | 128,708 | 128,408 | -0.23% | none |

These are **provider revisions**, not auction effects - the auction cannot subtract volume. All
four are far from any gate and none changed tier, so the tier result is unaffected. But a
settled artifact that claims *every* name rose is making a claim the data does not support, and
the 2026-12-04 artifact names all four instead. **A future fire should keep doing that**: report
the names whose volume came in lower rather than asserting one-sidedness the data contradicts.

### 7c. Which tape can measure the SETTLED VOLUME (cross-check map)

The settled figures were cross-checked against four independent tapes. The map matters, because
**one of them cannot measure the settled volume at all**:

| Tape | Settled VOLUME | Settled CLOSE |
|---|---|---|
| `market-recap get_quotes` (bridge, CNBC cross-checked) | **20 of 20 EXACT** | 20 of 20 exact |
| `tv_scan.py pull --columns name,exchange,close,volume` | 17 of 20 within 0.05% | **20 of 20 exact** |
| Nasdaq `/info` | **CANNOT measure it** | 19 of 23 within 0.5% |
| Cboe delayed-quote CDN | HTTP 403 | HTTP 403 |
| `polygon-io grouped_daily` (session bar) | not published upstream at 17:10 ET | not published upstream |

**Nasdaq `/info` cannot measure the settled volume.** Its `primaryData.volume` is a **LIVE**
cumulative figure that keeps accruing after the bell - it ran **ahead** of the settled
regular-session volume on **22 of 22** sampled names. A future fire that used it as the volume
cross-check would report a false disagreement on every name. Use it for the close
(`secondaryData`) only.

**`tv_scan.py pull --names` with the DEFAULT columns returns only 3 fields** (name, exchange, a
number) - a row with no close and no volume. Pass `--columns` explicitly, or the cross-check
silently compares the wrong column.

### 7d. A close disagreement is usually the AUCTION PRINT, not bad data

On the 4 of 23 sampled names where Nasdaq's official 16:00 close differed from Yahoo's 16:00 bar
by more than 0.5%, the mechanism is mechanical - checked against the 5-minute series:

| Ticker | Nasdaq official close | Yahoo 15:55 continuous | Yahoo 16:00 bar (settled) |
|---|---|---|---|
| `STDN` | 7.75 | 7.75 | **7.87** |
| `AGL` | 105.61 | 105.610 | **106.15** |
| `RACC` | 10.44 | 10.440 | **10.31** |
| `AVZO` | 6.94 | 6.940 | **6.90** |

Nasdaq's close equals Yahoo's **15:55 continuous print**; Yahoo's daily bar carries the **16:00
closing-auction print**. And on the 19 names they cover, `market-recap` and the TradingView
scanner **both agree with Yahoo**. So the settled daily bar's close is the auction print and a
single-tape disagreement is not a data error. This **changes no tier** (the tier rule reads `RVol`
and the catalyst, never the price) and flipped the sign of **no** published move.

This extends section 5 (the 2026-12-03 note on the same subject) with a **named mechanism** and
the two-tape confirmation it was missing.

---

## 8. What the 2026-12-04 fire produced (end-to-end)

Run unmodified against the published `2026-12-04-candidates.csv` with the board-derived catalyst
map:

```
settled_names: 928   board_rows: 928      (0 failures)
tier_counts_settled: A 11, SOFT_A 13, TECH_WATCH 341, B 561, C 2
changed: 58          (57 Tier B -> TECH_WATCH, 1 Soft-A -> Tier A)
```

Published counts were **10 / 14 / 284 / 618 / 2**. The one change to the tradeable end is
**`ULTA`** (published `RVol` 1.98, AT-GATE against the 2.0 gate; settled **2.01** - a Q3 FY26
beat and raise, the board's own catalyst).

**The catalyst map is the BOARD'S OWN classification, and it is verifiable.** Feeding the
**published** `RVol` back through `catalysts_1204.json` reproduces the board's published tier for
all **926** volume-tier names with **ZERO mismatches** - so the settlement changes only the
volume numerator. That check is cheap and it is the thing that catches a wrong catalyst map
before it silently re-tiers the whole book; it belongs in the next fire's routine.

**Series continuity:**

| Date | Names changed tier | Transitions |
|---|---|---|
| 2026-12-02 | 72 | 71 Tier B -> TECH_WATCH, 1 Soft-A -> Tier A |
| 2026-12-03 | 54 | 53 Tier B -> TECH_WATCH, 1 Soft-A -> Tier A |
| 2026-12-04 | 58 | 57 Tier B -> TECH_WATCH, 1 Soft-A -> Tier A |

The AT-GATE band caught **51 of 57** movers (89%) on 2026-12-04, against 41 of 53 (77%) on
2026-12-03.

---

## 9. Still open after the 2026-12-04 fire

- **The pre-close board's AT-GATE headline** (7a) - now a **second** data point. It wants the
  board to count the volume gates and name the Tier C rows separately.
- **The pre-close board's close claim** (finding 5) - unchanged, and 7d adds the mechanism and
  the two-tape confirmation.
- **No published checker for this slot.** `tools/check_in_play_artifact.py` takes `--slot
  open|preclose` only and FAILS a settled artifact - including the 2026-12-03 and 2026-12-04 ones
  - on the board-only sections. **That is expected, not a regression**: the settled artifact must
  NOT restate the whole board, so it has no gap annex, no market-context block and no `Files`
  section. A settled-slot checker would need its own rules (front-matter audit counts == the
  settled counts; changed-table rows == the number of tier changes; the per-name table covers
  every published name; no name moved down; the AT-GATE table lists exactly the AT-GATE movers;
  no halt count). The 2026-12-04 fire ran such a check ad hoc - **18 of 18 assertions passed** -
  but it lives in the fire, not in the repo. **A `tools/check_settled_artifact.py` would make it
  permanent.**

---

## 10. Findings from the 2026-12-22 fire (session `2026-12-22`)

### 10a. A NULL session bar is read as a ZERO volume, and that DEMOTES a name (OPEN - the engine still does this)

**The finding.** The settlement engine's `settled_volume_from_yahoo()` returns
`{"close": None, "session_vol": 0.0}` when Yahoo's daily bar for the session carries **no close
and no volume** - a bar that exists but has not been populated (a publication lag on a thin OTC
line). `reconcile()` then computes `RVol = 0.0` and re-tiers the name: the tier rule reads
`RVol >= 1.0` for TECH_WATCH, so a zero volume reads as **Tier B**.

Measured on the 2026-12-22 fire: **ORIB (Orion Bliss Corp., OTC)** - published on the 15:50 board
as **TECH_WATCH** with `RVol` 40.85 - came back from the pull as `close=None`,
`session_vol=0.0`, and the engine published it as **TECH_WATCH -> Tier B, settled `RVol` 0.00**.
That is a **false tier change and a false move DOWN**, and it is exactly the move the rule says
cannot happen: the settled volume can only carry a name UP across a gate. The truth is not "the
name fell to Tier B"; the truth is **"the name did not settle"**.

The engine's own `settled_names` counter is wrong for the same reason: it counts a name as
settled when its bar is null, so a run can report "740 of 740 settled" while one name was never
re-priced. Measured: the engine reported **740 settled**; the truth was **739 settled and 1
unsettled**, and the published tier counts were off by one (Tier B 498 instead of 497,
TECH_WATCH 208 instead of 209) because ORIB was demoted into Tier B.

**The fix (not yet made - it is in the repo's `tools/preclose_settled.py`, not in a fire).** A bar
with no close and no volume is a bar that has not been published yet, and it must be treated as
**NOT settled**, not as a zero volume:

1. In `settled_volume_from_yahoo()`, return `None` (not a dict with `session_vol=0.0`) when the
   session's bar has no close and no volume.
2. In `reconcile()` / the `settle` CLI, treat a missing settled entry as **not re-tiered**: the
   name keeps its published tier and is excluded from the tier counts' re-tally only if it is
   counted separately - i.e. the published tier is carried through so the counts still total the
   published number of names.
3. Publish the unsettled names by ticker in the artifact's Source health, and count them as a
   degraded source.

**Why it matters here.** The tier of ORIB was not in doubt, but the report was: a reader of the
raw engine output would have seen a name "moved down" on a settled volume that was never published.
The three tapes also disagree on ORIB's price and volume (Yahoo's daily series carries the
2026-12-21 close at 13.02 on 14,502 shares and no 2026-12-22 bar at all; the TradingView scanner
shows 0.4255 on 600,893 shares with an **unadjusted -96.7%** print that looks like a reverse split
the daily series has not applied; polygon has no row for the name on either session), so the name
needs the exclusion **and** the disclosure - a zero volume would have "resolved" a name whose
volume is genuinely unknown.

**The ad-hoc checks the 2026-12-22 fire ran** (18 of 18 assertions passed, and they belong in a
`tools/check_settled_artifact.py` - see finding 9):

- the per-name table covers every published name (740 rows);
- the AT-GATE table lists exactly the board's AT-GATE names (127, identical set);
- the changed table's row count equals the number of tier changes (36);
- the front-matter audit counts equal the settled tier counts;
- no name moved down;
- the unsettled name is held at its published tier and named in Source health.

### 10b. The settled volume was a floor this time too, but a much smaller one

Measured on the 2026-12-22 board: the published session volume was **97.6% of settled at the
median** (p10 80.0%), the published dollar volume rose **$204.4bn -> $222.4bn (x1.0882)**, and
**36 of the 739 settled names changed tier** - all 36 Tier B -> TECH_WATCH. TECH_WATCH grew
173 -> 209, Tier B fell 533 -> 497, and **Tier A stayed at 12 and Soft-A at 21**: no catalyst name
moved, and no Soft-A crossed into Tier A.

**25 of the 127 AT-GATE names moved and 11 movers sat below the 20% band** - the band caught 69%
of the movers this session, against 77% on 2026-12-03 and 89% on 2026-12-04. The band is a
heuristic, not a guarantee: the settlement pass is what finds the movers it misses.

**The two down-revisions were rounding trims** (SPRX x0.9789, CHPX x0.9944) - the volume
understatement is not strictly one-sided, as finding 7b already recorded.
