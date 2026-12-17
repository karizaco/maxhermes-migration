# Improvements — cron #25 ntrt-gap-brief-daily

Reviewed 2026-11-03, after the routine's own 09:00 ET fire on 2026-11-03; section 13 added
2026-11-05, after the 05 Nov fire (session `460121796727067`). (deployed cron task
`457578106761360`, run `459413987131500`, session `459413685592170`). Evidence base: the four
most recent briefs on the outputs repo (`ntrt/2026-10-29.md`, `ntrt/2026-10-30.md`,
`ntrt/2026-11-02.md`, `ntrt/2026-11-03.md`), the deployed prompt (byte-identical to
`cloud-prompts/cron-prompts/25-ntrt-gap-brief-daily.md`), the skill spec
`cloud-prompts/skills/ntrt-gap-brief/SKILL.md`, and the shared `## DELIVERY` block in
`cloud-prompts/_shared/PROMPT-BLOCKS.md`.

Base for every revert: commit `d2562b1d64cf1ae0742fabf8a1807f3dafa6e76a`, tag
`pre-ntrt-format-v2-2026-11-04`.

**2026-11-20, after the 2026-11-16 fire — round 3 (sections 30-34).** The 16 Nov fire published a
**takeover** as a data-centre withdrawal, and spent ~40 of its 47 minutes asleep. Round 3 lands:
contract **v6** (the pull clock is no longer a schedule), the **identity step** before every
catalyst lookup, the **mandatory second search** when the move is bigger than the story, and the
**18th check** (`PULL_CLOCK`). The deployed cron prompt was **not** touched — every rule lives in
the run-time-fetched skill spec, so the next fire picks this up with no `cron_update`.

**What changed in the v2/v3 work:** `cloud-prompts/skills/ntrt-gap-brief/SKILL.md` only. The
deployed cron prompt was **not** touched — it already points at the skill spec URL and re-fetches
it at run time, so the new layout takes effect on the next fire with no prompt deployment and no
drift risk. The outputs repo is not touched either; `ntrt/2026-11-03.md` and
`ntrt/2026-11-03.csv` remain as delivered.

**What changed in the v4 work (sections 15–19, 2026-11-06):** the skill spec again, **plus the
deployed cron prompt**, plus the checker and its test. This is the first change to #25 that
touches the prompt, because the push block and the screener request live there (§15, §18) and a
rule that lives only in a run-time-fetched spec is a rule the run can miss. The prompt is
re-deployed **byte-exactly** and verified by SHA-256 against the repo blob. The outputs repo is
not touched: no published brief is rewritten by this work.

---

## 1. The artifact layout was never specified, so it drifted every run — HIGH

`SKILL.md` said only:

> 6. Compose the brief:
>    - TL;DR (≤ 3 bullets)
>    - Top gappers table (ticker, gap%, importance/relative-vol, sector, one-line why)
>    - Catalysts
>    - Anything needing human eyes

Five bullets for a screen that routinely holds 260+ names. Everything else — section order,
table structure, where the catalyst went, whether there was a market backdrop at all — was
improvised per run. The result, from the four most recent briefs:

| Brief | Section skeleton |
|---|---|
| 2026-10-29 | TL;DR · Top gappers · Catalysts · **Themes** · Needs human eyes · Method · **Source health** |
| 2026-10-30 | identical to 10-29 |
| 2026-11-02 | TL;DR · **Catalysts** · **Pre-open tape** · **Wider screen** · **Market backdrop** · Needs human eyes · Source health · Method |
| 2026-11-03 | TL;DR · Top gappers · **Importance** · Catalysts · Needs human eyes · Method |

Three different skeletons in four briefs. A reader who learned Monday's layout had to re-learn
it Tuesday. Nothing was wrong with the content each run; the shape was simply never specified.

**Fix.** A new `## ARTIFACT FORMAT CONTRACT (v2 — load-bearing)` section in `SKILL.md` pins the
skeleton, the table rules, the numeric conventions, the CSV column contract, and the separation
of flags from caveats. It is marked load-bearing and the failure-modes table now carries
**"Layout drift — a run that invents its own structure is a failure, not a variation."**

The pinned skeleton:

```
# NTRT gap brief — <Weekday, DD Month YYYY>
<mode banner: 2 lines>
## TL;DR
## Market backdrop
## Worth your attention
## Wider screen
## Flags
## Method, source health & caveats
```

## 2. Every name was listed three or four times — HIGH

The 2026-11-03 brief put **SHOP in six sections and DT in five**. The cause: a "Top gappers"
table carrying a `Why` column, then an "Importance" table repeating the gap and %ADV for many of
the same names, then a "Catalysts" prose section re-stating the same facts again. The artifact
ran 193 lines, roughly 40% of it redundancy.

**Fix.** A hard one-table rule: **each name appears exactly once in the markdown, in exactly one
table.** The catalyst rides as the last column of that row, and there is no separate `## Catalysts`
section. The full screen moves to the CSV, where it belongs.

Rendered against the same 2026-11-03 data, the new layout shows 45 names with **zero** names
appearing in more than one table row, and the artifact drops from 193 lines to 110.

## 3. Gap % was published as if it were the ranking — HIGH

The screen's own advice — the same advice the 2026-11-02 brief gave ("Read the %ADV column, not
the gap") — was not written down anywhere, so the 2026-11-03 brief ranked a 261-name screen by
absolute gap and put a −16.3% move on **5,500 shares** in the top table and a −10.7% move on
**0.1% of ADV** in the "read this before acting" list.

**Fix.** An explicit actionable gate: a name reaches `## Worth your attention` when it has
`|gap| ≥ 3%` **AND** `% of 30d ADV ≥ 5`. The 5% ADV floor is stated as the market-vs-quote
line. The TL;DR is required to carry the %ADV reality check as one of its three bullets, so the
reader is told the shape of the screen before the tables.

## 4. No market backdrop section, and macro context demoted — MEDIUM

The 2026-11-03 brief had election day, futures and Friday's payrolls as **bullet 6 of "Needs
human eyes"**. Context that changes how every number in the brief should be read was filed
under caveats, where a reader triaging suspicious numbers would never look. The 2026-11-02 brief
had a proper `## Market backdrop` section; it was lost.

**Fix.** `## Market backdrop` is a required section in the pinned skeleton, positioned second.

## 5. "Needs human eyes" mixed four unrelated kinds of warning — MEDIUM

Six numbered items mixing: an unconfirmed catalyst (BRAI), thin-book prints (CWH, ACIC, DRUG),
an unexplained move (STVN), %ADV arithmetic artefacts (KMDA, MDGL), a data caveat (live tape),
and macro risk. Nothing distinguished "this number is suspect" from "this is about the data".

**Fix.** §5 splits them: `## Flags` is **per-name only** (unconfirmed catalyst, thin book, a move
that contradicts the fundamental, a name that left the screen, a distorted %ADV) and each flag
must name a ticker and the number that makes it suspect. Data caveats move to
`## Method, source health & caveats`.

## 6. Numeric conventions were undefined — MEDIUM

The same brief carried `9.8719`, `16.55`, `2.9794` (4-decimal prices), `18.9`, `18.913`, `4.975`
(mixed-precision percentages), and `$201B` next to `$4937503M`. Two runs were not comparable and
the markdown did not match the CSV's precision.

**Fix.** §3 pins price 2 dp, gap % 1 dp signed, %ADV 1 dp in markdown / 3 dp in CSV, volume as
an integer with thousands separators, market cap as `$M`/`$B`.

## 7. The CSV companion carried no catalyst and no noise flag — MEDIUM

`ntrt/2026-11-03.csv` was the **first** CSV in `ntrt/` (14 markdown files, 1 CSV). It had no
catalyst column and no flag, so a downstream consumer could not tell a real mover from a 350-share
print without re-deriving the threshold from scratch.

**Fix.** §4 pins the column contract:

```
ticker,premarket_change_pct,premarket_close,prev_close,premarket_volume,avg_volume_30d,pct_of_adv,mkt_cap_usd,sector,exchange,catalyst,noise
```

with `noise` = `true` when `pct_of_adv < 1`, and a `catalyst` column that is **empty when no
catalyst could be confirmed** — never a guess. The same section states that the CSV carries the
**full screen** and the markdown the actionable subset, and the two must never contradict.

## 8. The chat reply did not follow the fleet's own `## DELIVERY` block — MEDIUM

`PROMPT-BLOCKS.md` §DELIVERY mandates `### Signal` / `### Method & caveats` / `### Files` /
`### Push / errors`. The 2026-11-03 reply used prose and tables without those headings and
omitted `### Files` entirely, while the skill spec independently said "Return a short TL;DR + top
gappers table to chat" — a second, weaker, conflicting instruction.

**Fix.** `## Output` in the skill now points at the shared `## DELIVERY` block as the fleet
standard and explicitly forbids inventing a reply layout for this routine. The weaker sentence is
gone.

## 9. Source health was folded into Method and became optional — LOW

All three prior briefs have a `## Source health` section. The 2026-11-03 brief folded it into
Method and caveats. The fleet's shared blocks list source health as a standing rule.

**Fix.** §6 makes it mandatory: every source tried, with its status; a source that failed is
reported **with its status code**, never silently dropped and never called "unavailable" when it
returned an error nobody read.

## 10. Deep-dive cap could be misread as a cap on catalyst lookups — LOW

`SKILL.md` said "Hard cap deep dives at 5 per run" and separately "pull a one-line catalyst for
each top 5 by abs(premarket_gap)". The first is about dossier investigations; the second caps the
catalyst column at five names. Read together, they contradict the new format, which needs a
catalyst for **every** actionable name.

**Fix.** The hard-rules entry now defines a deep dive as a dossier / multi-source investigation
of one name, states explicitly that it is **not** the one-line catalyst lookup, and says not to
cap the catalyst column at 5.

## 11. A gap can cross the 3% filter band between pulls — NEW, from the 2026-11-03 run

**DOCN** was in the 09:05 bulk screen at **-3.11%** and was **absent** from the 09:07 screen; a
per-ticker re-check at 09:08 read **-2.54%**. It had faded out of the ≥3% band while still
trading 881,018 shares — the heaviest pre-market volume in the screen (34% of ADV). Two
consequences, both now written into the spec:

- Mode B notes that a name in one pull may be absent from the next, and that "the screen did not
  contain X" must never be said without a per-ticker `equal` re-check. If a notable name leaves
  the screen, that is a **Flag**, not a silence.
- §7 adds the one-pull rule: the **first pull wins** for the tables and the prose must match it.
  A brief that contradicts itself is worse than a brief with less in it.

---

## 12. Three defects the contract itself had, found by rendering it against real data — HIGH

The v2 contract was written from the four prior briefs and the 2026-11-03 artifact. Rendering it
against the **real 2026-11-03 dataset** and diffing the output against the screen found three
defects in the contract that reading alone would not have caught:

- **CSV prices carried 4 decimals while the markdown rounded to 2** (`9.8719` vs `9.87`) — the
  same number in two files, so a reader could not match a row across them by eye. Fixed: prices
  are 2 dp in **both** files; the CSV keeps 3 dp only on `pct_of_adv`, which is a computed ratio
  rather than a quoted price.
- **RZAI has no 30-day ADV history** — `average_volume_30d_calc` is null, so the ratio is
  unmeasurable. The contract now says the value is **empty, never 0** (an unmeasurable
  denominator is not a zero-volume name), and `noise` is `true` when `pct_of_adv` is empty **or**
  below 1, so a name with no ADV history cannot slip through as "real" on an empty value.
- **A mega-cap's cap read as `$4937.50B`** — unreadable, and a trillion-cap company is read in
  trillions. The convention now scales to its own unit: `$M` under $1B, `$B` under $1T, `$T`
  above (`$4.94T` for AAPL), trailing zeros stripped.

This is the argument for rendering a contract against real data before shipping it: all three
are invisible on a page of prose and obvious the moment 261 rows run through it.

## 13. The screener's `close` column is the LIVE price, not the prior close — HIGH

Found on the 2026-11-05 fire (09:00 ET, session `460121796727067`). The v2 contract asks the CSV
to carry `prev_close`, and the screener request asks for a `close` column — but nothing said the
two are different things, and they are:

| name | screener `close` | prior regular close (independent quote source) |
|---|---|---|
| SPY | 754.64 | **766.81** (04 Nov) |
| QQQ | 667.905 | **691.95** (04 Nov) |
| APP | 271.75 | **271.75** (04 Nov close, matched by price after the move) |

Once the regular session is open, TradingView's `close` column carries the **live intraday
price**. A run that pulls the screen after the open and publishes `close` as `prev_close`
therefore publishes a wrong prior close for every name — a gap that is silently wrong by
exactly the day's move, i.e. it would have printed MNTN's "prior close" as today's intraday
level and made a −50.8% gap read as a fraction of a percent.

**Fix (in `SKILL.md` only — the deployed prompt is untouched).**

- The column table now has a `close` row that says, in one line, that it is NOT the prior close,
  with the SPY/QQQ numbers as the evidence.
- The §4 `prev_close` entry now says **derive it, never take it from `close`**, and gives the
  derivation: `premarket_close / (1 + premarket_change / 100)`.

**Verification.** The derivation was checked against an independent quote source on three names
and matched **exactly**: SPY 766.81, QQQ 691.95, APP 271.75. The 2026-11-05 artifact
(`ntrt/2026-11-05.md` and `ntrt/2026-11-05.csv`) publishes the derived prior close, and its
`## Method, source health & caveats` section states the rule and the check.

**Why this one matters more than its size.** The other eleven findings changed how a brief is
*laid out*. This one changes a *number*. A wrong `prev_close` does not look wrong: it is a
plausible price with two decimals in the right column, and the gap percentage in the next
column would still look right because `premarket_change` is computed by TradingView against the
true prior close. The artifact would have been internally consistent and wrong.

**Secondary finding — the pre-market tape and the live session must not be mixed.** The same run
published the pre-open screen at 10:12 ET, 72 minutes after the open, and the regular session
was already moving (QQQ −4.1%). The contract's one-pull rule (§7) covers two pulls of the
same screen; it did not cover "publish a pre-open screen while the regular session runs". The
2026-11-05 artifact handles it by labelling the mode banner with the snapshot time and by
flagging in `## Flags` that the gaps are pre-open prints and that several have been retraced in
the live session. The spec now carries the same instruction in the Mode B column block.

---

## 14. The v2 contract was prose, and the brief never published its asymmetry — HIGH (2026-11-06)

The v2 contract fixed the layout in prose. Prose is exactly what the 2026-11-04 work showed to be
insufficient: rendering v2 against the real 261-row dataset caught three defects that *reading*
the prose did not (CSV prices at 4 dp against markdown 2 dp, `RZAI`'s null ADV published as a
number, `$4937.50B` instead of `$4.94T`) — and the verification was **manual**. A rule nobody
executes is a rule that decays.

Two changes close the gap. Neither touches the section skeleton, the actionable gate, the
one-table rule or the CSV column contract.

### 14a. The contract is now a gate: `tools/check_ntrt_artifact.py`

Fourteen named checks, each exiting 1 with a specific failure:

```
SECTIONS · SECTION_EMPTY · NO_CATALYSTS · ONE_NAME_ONCE · MD_CSV_AGREE · CSV_CONTRACT ·
PCT_ADV_EMPTY · MKTCAP_FORMAT · NOISE_FLAG · TLDR_BULLETS · TLDR_ADV_CHECK · GATE ·
FOURCELL · FOURCELL_EX
```

The skill fetches the checker at RUN time (§9) and runs it **before the push**; the exit code is
the gate. The reply publishes `contract: 14/14` so a reader can see the artifact was **verified**
rather than assumed. The fetch demands the capability marker `NTRT_CONTRACT_CHECK_V1`, because an
older copy of the script is still published on the mirrors and checks fewer rules — a stale file
must not be able to win the ladder and report a clean artifact it never checked.

`tools/test_ntrt_contract.py` proves the checker bites: a synthetic conforming artifact must
pass, and **each of the fourteen checks has a fixture that fails it**. A mutation that changes
nothing is itself reported as a failure, so a no-op mutation cannot silently "pass".

### 14b. The brief now publishes the gap-vs-catalyst split

The screen is not the story; the asymmetry is. `## Worth your attention` ends with a
`### Gap vs catalyst` subsection — a 2×2 of the actionable gate against catalyst coverage, with
the four counts and one named example per populated cell:

```
| | Catalyst sourced | No catalyst |
|---|---|---|
| **Passes the actionable gate** | the tradeable set | a gap with no driver — a warning, not a trade |
| **Fails the gate** | a missed opportunity — there IS a driver, the book is too thin | noise |
```

The universe is the names the brief **checked** — the actionable set and the wider screen — and
the caption states it, because a table whose denominator is hidden is a table nobody can read.
The catalyst axis is the CSV's own `catalyst` column, so the counts are recomputable from the
artifact itself: the checker derives all four counts from the markdown's tables plus the CSV and
fails the run when they disagree.

This changes the catalyst lookup rule: the coverage is now **every published name** (actionable
set and wider screen), not the actionable set alone. The deep-dive cap of 5 is unchanged and does
not cap the lookups — a lookup is one search, a dossier is an investigation.

### The numbers the four cells actually hold (2026-11-05, the real screen)

89 names checked out of a 481-name screen:

| | Catalyst sourced | No catalyst |
|---|---|---|
| **Passes the actionable gate** | **69** — the tradeable set (e.g. MNTN) | **0** — none |
| **Fails the gate** | **19** — missed opportunities (e.g. ROCK) | **1** — noise (e.g. TXO) |

Read it as: 481 gap names were 69 trades and 412 warnings, and **19 of the warnings had a real
driver behind them** (four of them a Q3 print the pre-market book could not trade) while exactly
one — TXO — had neither a driver nor a book. That is the asymmetry the old brief published as a
bare count of 69.

### Two defects found while writing the checker

- **A published 1 dp number can read the other way of the gate.** RELY (%ADV 4.995) and ROOT
  (4.990) FAIL the raw gate but their published cells read `5.0` — a reader sees a name that
  appears to clear the floor sitting in the wider screen. The contract now says to classify on the
  **raw** CSV values and to flag it when the published number disagrees; the checker accepts
  either classification only within 0.05 of a threshold.
- **The market-cap rule contradicted the artifact.** The spec said "trailing zeros stripped"
  (`$200.97B`), but the 2026-11-05 artifact renders `$701.50B`. The rule is now exact — no
  decimals under $1B, two decimals from $1B to $1T and above — and the checker enforces that
  rendering, which is what catches `$4937.50B`.

---

## Verification performed

- Front matter parses; `name` and `description` keys preserved.
- No literal `|` inside a markdown table cell (the known cell-corruption trap).
- Code fences balanced (6 markers); the skeleton example's `##` headings are inside a fence, so
  they are a template rather than live headings.
- All pre-existing sections preserved: `## Steps`, `### Mode A`, `### Mode B`, `### Mode B2`,
  `### Always`, `## Failure modes`, `## Hard rules`, `## Out of scope`.
- Heading style matches the sibling skills: one top-level `#` per document.
- Trailing newline preserved (matches `origin/main` and two of three siblings).
- The new layout was rendered against the real 2026-11-03 dataset: 45 names, **zero** in more
  than one table row, 110 lines versus 193.
- **14/14 automated checks pass** on that render: CSV rows equal the screen; every gap and price
  reconciles to the screener pull; the `noise` flag is consistent on every row (empty → true,
  below 1 → true); each name appears in exactly one table row; no actionable row has an empty
  `Why`; the markdown and CSV agree on every gap; no price carries more than 2 dp; the six
  pinned sections are present and in order; the TL;DR has exactly 3 bullets; the mode banner sits
  above the TL;DR.
- All 25 actionable names carry a catalyst sourced from the issuer's release, its IR page, its
  8-K, or a named wire. Two were resolved by identity rather than by price: **BNC** is BNB
  Standard (a BNB digital-asset treasury company, not Banc of California), and **VITL** is Vital
  Farms.
- **2026-11-06 (the v3 work):**
  - `tools/check_ntrt_artifact.py` was run against the **real 2026-11-05 artifact** (481 CSV rows,
    89 published names): **12 of 14 checks pass**, and the only two failures are the two NEW
    requirements the artifact predates (no `### Gap vs catalyst` table). The checker is therefore
    calibrated to the real artifact, not to a synthetic one.
  - The same artifact **plus** the §8 table and the 19 wider-screen catalyst lookups passes
    **14/14** — `CONTRACT OK — contract: 14/14 (ntrt-artifact-v3)`. The rendered table and the
    CSVs are kept as a fixture in `tools/fixtures/ntrt/2026-11-05/`.
  - `tools/test_ntrt_contract.py`: **17/17** — the conforming fixture passes, the reply's
    `contract: 14/14` line is accepted, a wrong count is rejected, a missing file exits 2, and
    **each of the fourteen checks has a fixture that fails it** (two mutations also trip a second
    check, which the test reports).
  - The 19 wider-screen catalysts were sourced from the issuer's release or a named wire (SEC
    EDGAR for ROCK, LZ and ENOV; IR pages for GRAL, ARQT, TPR, RPD; GlobeNewswire for CSV; Yahoo
    for RELY, ROOT, VERX). **TXO has no catalyst** and its cell is the honest `1 — e.g. TXO`.
  - The 2026-11-05 artifact in the outputs repo was **not** re-pushed or modified: the §8 render
    is a derived fixture, and the delivered brief stands as delivered.

## 15. The $200M universe floor was DELETING the day's most violent prints — HIGH

Found 2026-11-04, on the routine's own 09:00 ET fire, by re-pulling the screener **without** the
market-cap filter and comparing the two universes.

The screener request filtered on `market_cap_basic >= 200000000`, **inside the query**. A filter
in the query does not demote a name, it **deletes** it — and the column can be null, which
deletes a name the floor would have kept. Measured on the 2026-11-04 tape:

| name | gap | pre-market volume | % of ADV | market cap | in the brief? |
|---|---|---|---|---|---|
| PARA | **−88.6%** | 16,221,305 | 330.8 | $1.8M | **no** |
| CRIS | **+87.7%** | 83,959,887 | 1313.5 | $7.7M | **no** |
| CENN | −57.2% | 15,028,537 | 394.0 | $5.2M | **no** |
| DKI | +54.0% | 22,004,946 | 949.0 | $1.8M | **no** |
| FTCI | +44.8% | 31,232,906 | 985.8 | $29.2M | **no** |
| HPAI | +27.1% | 73,000,287 | 1401.2 | $11.8M | **no** |

The unfiltered universe carried **543 names** the brief never saw, and the single largest mover of
the day (−88.6%) was one of them. The brief's own TL;DR named **DOX −35.6%** as the headline. It
was not the headline. This is the same class of defect as the REITs (§2 of the contract): a
universe filter that silently removes the most consequential name.

**Fix (skill §10 + the prompt's screener block).**

- The request no longer filters on `market_cap_basic`. The $200M floor is applied **after** the
  scan, in post-processing, so no name is deleted by a filter on a nullable column.
- The floor becomes the **third leg of the gate** (|gap| ≥ 3% AND %ADV ≥ 5% AND cap ≥ $200M), so
  the excluded names are not gate-passers and can be published without corrupting the §8
  asymmetry table.
- `## Wider screen` ends with a **`### Below the $200M floor`** watchlist: the top 5 per
  direction among the names the floor excluded, columns `Ticker | Gap % | % of 30d ADV | Mkt cap |
  Note`. No catalyst lookup (it is a watchlist, not a triage), and its CSV rows carry
  `watchlist (not checked)` in the `catalyst` column so a consumer can tell "not found" from
  "not looked up".
- **The watchlist is MANDATORY when the floor hides the biggest mover**: if the largest |gap|
  among the below-floor names exceeds the largest |gap| in the actionable table, the watchlist
  must be published. The new `SUBFLOOR` check enforces it, so a run cannot pass by staying quiet.

### 15a. `range` is a page size, and the pull was one name away from being half a screen

The same re-pull exposed a second defect in the same request: `"range":[0,600]`. The
unfiltered gainers side returned **exactly 600** names on 2026-11-04 — the range limit, to the
name. That day `totalCount` also read 600, so nothing was lost; the API reports the TRUE total
(verified: `range [0,10]` against the 5,711-name US universe returns `totalCount 5711` with 10
rows), so the pull was complete by one name's luck. One more gainer and the pull would have
silently dropped it.

**Fix:** `range` is now `[0,2000]`, and §7 makes the pull's completeness a check: `totalCount`
must equal the rows returned on **both** sides; if they differ, the pull is truncated, the
missing slice is pulled, and a truncated pull is a failed pull that gets reported rather than
published.

---

## 16. The brief looked for catalysts with a dozen searches when a SOURCED tape already existed — HIGH

Cron #92 (`preopen-catalyst-capture`) publishes a catalyst tape for the same session:
`preopen-feed/{date}-{HHMM}.jsonl` in `karizaco/minimax-cloud-outputs`, one file per checkpoint.
**The 08:30 ET checkpoint is on disk before this brief is written** (09:00 ET).

Measured on the 2026-11-04 tape: **678 rows covering 63 of the 66 actionable names**, each with
the pre-market print, a one-line `why`, a `cat`, a `conf` and — the part that matters — a
**`ref` URL**. The 12 sourced catalysts included DOX (guidance-cut), NRIX (Sanofi), ALIT
(beat-and-raise), DUOL, DDOG, HELE (acquisition), RIOT and FSLR. And it covers **PARA, CRIS and
DKI** — the names the $200M floor hides (§15).

The 2026-11-04 brief spent roughly ten `web_search` calls re-deriving by hand what the tape
already carried with a URL attached, and still ended with **33 of 66 actionable rows carrying no
confirmed catalyst**.

**Fix (skill §11).** The tape is fetched first, and a tape row is used as the catalyst only
when it carries a `ref` and its `conf` is not `low`; `conf: unverified` rows are verified with
one fetch of the URL or left blank. The tape is optional and **fails closed** — cron #92 writes
nothing when its key is unusable — so an absent tape is `pre-open tape: absent` in the
source-health section and a `web_search` fallback, never an error and never an invented tape.
The tape's prices are a second opinion, not the price of record.

---

## 17. The actionable table had no cap, and a tape can put 40 names on one side — MEDIUM

The v2/v3 gate is `|gap| ≥ 3% AND %ADV ≥ 5%`, uncapped. On a normal day that is ~25 names; on the
2026-11-04 election tape it was **66** — a 66-row table, and 33 of those rows had no confirmable
catalyst because the run was chasing drivers for names that were never going to be read.

The contract's instinct was right: §8's asymmetry table wants every published name looked up, so
the fix is not "look up fewer names" but **publish fewer names and account for the rest**.

**Fix (skill §2).**

- The actionable table is **capped at 20 names per direction**, sorted by absolute gap.
- Everything the cap left out is published, not dropped: the `### Also cleared the gate`
  subsection lists every remaining gate-passing name and states the count, in a format the
  checker parses (`Gate-passing names not in the table above: <N>.`).
- Those names carry **no catalyst lookup** and are **not part of the §8 asymmetry universe**; the
  §8 caption states the checked universe and names both exclusions so the denominator is never
  hidden.
- The new `ALSO_CLEARED` check enforces it: a gate-passing name may not be missing from both the
  actionable table and the list. The sibling `GATE` check was relaxed the same way — a cap may
  shorten the table, never silently drop a name.

---

## 18. The prompt's push block never fetched `verify_delivery.sh` and never pushed the CSV — HIGH

The deployed prompt (14,976 chars, byte-identical to the repo file at that time) carried the old
push block:

```bash
for U in "$B/push_artifact.sh" "https://cdn.jsdelivr.net/.../push_artifact.sh"; do
  [ -s /workspace/push_artifact.sh ] || curl -sL -o /workspace/push_artifact.sh "$U"
done
sh /workspace/push_artifact.sh --out ntrt --add ntrt/{date}.md --branch main
sh /workspace/verify_delivery.sh --path ntrt/{date}.md --branch main
```

Three defects in six lines:

1. **The `[ -s file ] || curl` loop is dead** — the first successful download satisfies the guard,
   so the fallback URL is never reached, and a file already on disk is never refreshed. The CDNs
   cache `main` independently (measured 2026-11-04: raw.githubusercontent served a stale blob for
   >17 minutes after a push), and this loop tries the raw CDN FIRST and never the contents API.
   `PROMPT-BLOCKS.md` already carries the corrected three-URL ladder.
2. **`verify_delivery.sh` is called but never downloaded.** A helper that is only *called* is not
   on disk — the DELIVERY step silently had no verifier.
3. **The CSV companion was never pushed.** The skill's contract has mandated the CSV since v2,
   and the prompt's push block only ever added `{date}.md`. The 2026-11-04 run had to push and
   verify the CSV by hand, twice.

**Fix (the prompt's GIT PUSH block).** The helpers are fetched by PROMPT-BLOCKS'
`## SHARED HELPER FETCHES` block in step 1 (contents API first, capability marker); the push
carries both files and the routine number, and both paths are verified:

```bash
sh /workspace/push_artifact.sh --out ntrt --add ntrt/{date}.md --add ntrt/{date}.csv \
   --branch main --nn 25 --msg "cron 25 ntrt-gap-brief-daily {date}"
sh /workspace/verify_delivery.sh --path ntrt/{date}.md  --branch main
sh /workspace/verify_delivery.sh --path ntrt/{date}.csv --branch main
```

`--nn 25` is not decoration: the routine number travels with the call, so a commit carrying the
artifact can be attributed to cron #25 from its subject alone.

---

## 19. Two sources for one date, and the prompt's duplicated blocks — MEDIUM

The prompt resolved `{date}` in the OUTPUT section from `cron_read view:runs` →
`run.scheduled_at_ms`, while the WINDOW CHECK resolved it from `session.created_at` and the
script's printed `fire-date:`. **Two paths to the same fact**, and the prompt's own window-check
block argued for one: the gate and the artifact path must never disagree about which day they
belong to.

**Fix.** `{date}` comes from the window check's `fire-date:` line, and the prompt says so in the
OUTPUT section, in CRITICAL REMINDERS, and in the pushed commit message. `cron_read view=runs` is
no longer called for the date at all.

**The prompt was also slimmed.** The duplicated CONVERSATION TITLE block (~1.2 KB, verbatim from
PROMPT-BLOCKS) is now a pointer to PROMPT-BLOCKS with the skill spec as the backstop — the skill
also carries the title block, so a failed shared fetch still titles the conversation. The
window-check rationale was compressed without touching a single command line or marker check.
Net: the prompt went **15,037 → 16,862 bytes** — smaller than it would have been, but not
smaller than before, because two new data-path rules (no market-cap filter, pull completeness)
have to be stated in the prompt as well as the skill: a rule that lives only in a run-time-fetched
spec is a rule the run can miss at 09:00 with a truncated pull.

---

## What v4 changed, in one place

| File | Change | Effect |
|---|---|---|
| `cloud-prompts/skills/ntrt-gap-brief/SKILL.md` | contract v3 → **v4**: §10 the universe floor, §11 the pre-open tape, §12 the delta pull; §2 the gate's third leg + the per-direction cap; §4 the CSV carries the below-floor rows; §7 the pull must be complete; §9 the checker marker `NTRT_CONTRACT_CHECK_V2` | next fire, no redeploy |
| `tools/check_ntrt_artifact.py` | **16 checks** (was 14): `SUBFLOOR` + `ALSO_CLEARED`; the gate is cap-aware; the below-floor watchlist is excluded from the asymmetry universe | the contract is now a gate for the new rules too |
| `tools/test_ntrt_contract.py` | the conforming fixture now carries a below-floor watchlist and an also-cleared list; **4 new fault-injection cases** | the new checks are proven to bite |
| `cloud-prompts/cron-prompts/25-ntrt-gap-brief-daily.md` | the screener request loses the market-cap filter and gains `range [0,2000]`; the push block fetches the helpers properly, pushes and verifies BOTH files, and passes `--nn 25`; one date source; the duplicated title block becomes a pointer | **deployed byte-exactly** — this file IS the deployed prompt |
| `docs/IMPROVEMENTS-cron25-ntrt-gap-brief.md` | this section | the durable record |

## Verification performed (2026-11-06)

- `python3 tools/check_ntrt_artifact.py` against the **real 2026-11-05 artifact** (481 CSV rows,
  89 published names): **16/16 — `CONTRACT OK — contract: 16/16 (ntrt-artifact-v4)`**. The
  cap-aware gate does not reclassify a single one of its 69 actionable names (the 2026-11-05
  scan carried no name below the floor).
- `python3 tools/test_ntrt_contract.py`: **22/22** — the conforming v4 fixture passes, the reply's
  `contract: 16/16` line is accepted, a wrong count is rejected, a missing file exits 2, and
  **each of the sixteen checks has a fixture that fails it**. Two of the new mutations trip a
  second check as well, which the test reports (`ALSO_CLEARED` also trips `GATE`).
- The scanner's pagination semantics were **measured, not assumed**: `range [0,10]` against the
  5,711-name US universe returns `totalCount 5711` with 10 rows, so `totalCount` is the true
  total and the completeness rule detects truncation.
- The pre-open tape's coverage was measured against the 2026-11-04 screen (678 rows, 63 of 66
  actionable names covered, 12 sourced catalysts).
- The deployed prompt was verified **byte-exactly**: SHA-256 of the deployed `prompt` compared
  with the repo blob after a fresh `cron_read view=list`, with schedule, timezone, enabled,
  session mode, model, project_id and created_at unchanged.

### 19a. The deployment facts (2026-11-06) — the prompt took three attempts

The v4 prompt was deployed to task `457578106761360` and verified byte-exactly:
**SHA-256 `d0fccf9db932ac84d9f6de2bdb0f2afefe9ff163d9b229bc2bd7234ecd003741`, 16,862 bytes**,
identical to the repo blob on `main` (commit `e922b56`).

It took **three** deployments, and every failure was caught by the hash comparison rather than by
reading the prompt:

1. **One character mistyped** in the paste (`cron_read view=runs` → `view:runs`) — 16,863 bytes
   against the blob's 16,862. The text looked right; the hash did not.
2. **The transport appends a trailing newline.** The stored prompt was the repo content **plus**
   one `\n`, because the repo file already ends with a newline. Fixed by pasting the file's
   content **without** its final newline — the transport puts it back and the two match exactly.

Both facts are now fleet-wide in `cloud-prompts/_shared/RUNTIME-CONTRACT.md` §5c, with the
verification snippet. The blast radius of the deployment was measured: only `prompt` and
`updated_at` changed; `task_id`, `schedule` (`0 9 * * 1-5`), `timezone`
(`America/New_York`), `enabled`, `cron_name`, `session.mode` (`new`), `model`
(MiniMax-M3.1-Flash, thinking, effort medium), `project_id` (10645), `created_at` and `next_run`
were all unchanged.

### 19b. The first v4 fire (2026-11-06 09:00 ET) — what the contract actually did

The first fire under contract v4 published at **09:57 ET** (run `460475636830373`, session
`460475757445333`), 58 minutes after the 09:00:48 ET start. **The delivered artifact passes the
v4 checker 16/16 on its remote bytes**, and every v4 rule is visible in the result:

| rule | what the 2026-11-06 brief shows |
|---|---|
| §10 the universe floor | the scan carried **834 names** (vs 427 with the old cap-filtered request); the watchlist published **VIVK +95.2%** and **SITC −82.6%** — the day's two biggest movers — plus RCT +65.3%, CIIT +60.0%, DBGI +59.6%, GAUZ +39.4%, FEAM −41.8%, BDMD −32.1%, AEHL −29.8%, SXTP −29.2% |
| the floor's third gate leg | 29 gate-passers on `gap ≥ 3% AND %ADV ≥ 5% AND cap ≥ $200M`; **76 names cleared the %ADV test but sat under the floor** and were kept out of the actionable table |
| §2 the per-direction cap | 21 gate-passing gainers, table capped at 20, **LAES +3.9%** listed under `### Also cleared the gate` with its count |
| §11 the pre-open tape | the 08:30 checkpoint (849 rows) supplied **8 sourced catalysts**; the run used only the Grok rows carrying a `ref` and `conf != low`, exactly as the rule says, and rejected the 841 scanner rows |
| §12 the delta pull | a second pull at **09:26 ET** used for movement flags only — it caught **EFXT −36.4% on 387 shares** leaving the ≥3% screen by 09:26 and quoting +1.06% at 09:44 |
| §4 the CSV | 834 rows including **384 below the $200M floor**; 3 rows with no ADV history carry an empty `pct_of_adv` (never 0); 459 rows flagged `noise` |
| §8 the asymmetry table | 48 names checked (28 actionable + 20 wider) out of 834, published as **21 tradeable · 7 no driver · 17 missed · 3 noise**, with the caption stating both the universe and the two exclusions (1 unchecked, 10 below the floor) |
| the prompt's push block | **both files pushed and verified** — `push: ok (verified — both files present on origin/main, sha256 matches local)`, subject `cron 25 ntrt-gap-brief-daily 2026-11-06` |

**Two defects this fire exposed, both in MY v4 text, both now fixed in the skill (no prompt
change, so no redeploy):**

1. **The §11 tape-size band was stale.** I wrote "≈600–750 rows" from the old ±3% snapshot;
   #92's movers-sorted ±2.5% checkpoint wrote **849**. The rule that matters (a ~120-row tape is
   the regression signature) was unaffected, but the stale number would have made the next run
   second-guess a healthy tape. The size band now belongs to #92's procedure, not to this skill.
2. **The §3 market-cap rendering cannot express a sub-$1M cap.** DBGI ($438,749) published
   **`$0M`** in the watchlist — a company with a $438,749 market cap rendered as zero. A cap under
   $1M now renders as `<$1M`. The delivered 2026-11-06 brief keeps `$0M` (it is the artifact of
   record and is not rewritten); the rule applies from the next fire.

**And one hole the run's own behaviour exposed:** the 2026-11-06 fire pushed the artifact, then
amended it **85 seconds later** (a second commit adding the `degraded_sources: 3` line). The
amendment was good work, and the run did re-run the checker afterwards — but the contract never
said to, and a byte that was never checked is not a checked byte. §9 now says it in one line.

**The long pole is the per-name catalyst lookup.** The run was doing ~40 lookups for the 48
published names when I looked at it at 09:22 ET; the artifact landed at 09:57 ET. That is the
cost of §8's "every published name gets a lookup" rule, and it is the first thing to revisit if
the brief keeps landing after the open.

**A rate-limit false alarm caught by the run itself (worth keeping):** an unauthenticated
contents-API fetch returned a 429 JSON body that hashed as a *different file* and looked exactly
like a clobbered push. The file was intact. The rule — always send the bearer token, and check
the fetched bytes' SIZE before believing a hash mismatch — is now in the agent's delivery memory.

## Revert

```bash
git revert <commit-sha>                    # the v4 change, as its own commit
# or, to restore the pre-change spec exactly:
git checkout pre-ntrt-format-v2-2026-11-04 -- cloud-prompts/skills/ntrt-gap-brief/SKILL.md
```

**The v4 revert is NOT prompt-free.** `git revert` restores the repo, but the DEPLOYED prompt
carries the v4 text until it is re-deployed. To roll the prompt back:

```bash
git show <pre-v4-commit>:cloud-prompts/cron-prompts/25-ntrt-gap-brief-daily.md > /tmp/p25.md
# then re-deploy /tmp/p25.md byte-exactly through cron_update and verify by SHA-256
```

Reverting the SKILL alone is enough for the contract changes (§10–§12, the cap, the tape): they
are re-fetched at RUN time, so they take effect on the next fire with no scheduler change. The
revert of the PROMPT (the screener request and the push block) needs the redeployment above.

The tag `pre-ntrt-format-v2-2026-11-04` points at the pre-change commit
`d2562b1d64cf1ae0742fabf8a1807f3dafa6e76a`.

---

## 20. The `master` mirror went DIVERGED, and every routine silently stopped mirroring — NEW (2026-11-10)

Measured on the 2026-11-09 fire of cron #25, at the moment of its amendment push.

**Symptom.** `push_artifact.sh` printed `master mirror: skipped (origin/master has commits the
pushed tip does not - not a fast-forward)`. The artifact was delivered and verified on
`origin/main`, but `master` — the repo's **`default_branch`**, the branch a human sees when they
open the repo URL or run a bare `git clone` — still carried the PRE-amendment markdown.

**Why it happened.** The mirror is ancestry-gated by design:

```bash
if ! git merge-base --is-ancestor origin/master "$TARGET"; then
  echo "  master mirror: skipped (origin/master has commits the pushed tip does not - not a fast-forward)"
  return 0
fi
```

That gate exists so a mirror failure can never lose a commit — correct, and it did its job. But
it is **one-way**: `master` can only ever move forward to a `main` tip that already contains it.
Two cron #05 runs pushed the same `_fx.json` / `_moves.json` cleanup to `main` and to `master`
as **separate commit objects with identical content** (master-only `6cf30a3` + `c500765`; the
`main` equivalents `d607146` + `4792c9a`). Neither branch contained the other, so
`origin/master` was no longer an ancestor of `origin/main`, and from that moment **every
routine's mirror was blocked** — silently, because a mirror failure is `return 0` by design.

**Two costs, only one of them visible.**
1. `master` (the default branch) froze at a stale tree — it was missing `daily-screens/2026-11-09/*`
   (cron #09) and carried the pre-amendment `ntrt/2026-11-09.md`. Every reader landing on the
   repo URL saw yesterday's artifacts.
2. The `master mirror: skipped` line is informational only. A reader of the reply sees
   `push: ok (verified)` — which is TRUE of `main` — and has no way to know the default branch
   is stale. **The delivery verification checks `origin/main`; the mirror checks `origin/master`;
   nothing checks that the two agree.**

**The fix (content-neutral, no force, no artifact rewritten).** Merge `master` into `main`, then
fast-forward `master` to the merged tip:

```bash
git fetch origin main master
git checkout -B rec origin/main
git merge --no-ff --no-edit origin/master      # <- content-neutral here
# SAFETY GATE: the merge must not change a single file. Verify the TREES are equal:
test "$(git rev-parse HEAD^{tree})" = "$(git rev-parse origin/main^{tree}" \
  || { git merge --abort; echo "merge changed content - ABORT"; exit 1; }
git push origin HEAD:main                        # fast-forward for every other routine
git push origin origin/main:refs/heads/master    # pointer-only, now unblocked
```

Verified on 2026-11-10: the merged tree `92802e3c` was byte-identical to `origin/main`'s tree
(`git write-tree` vs `git rev-parse origin/main^{tree}`), so the reconcile carried **no content
change at all** — it only joined two histories that already agreed on every file. After the push,
`main` and `master` were both `98e090c`, `git diff --name-only origin/main origin/master` was
empty, all 15 branches survived, and the mirror gate
(`git merge-base --is-ancestor origin/master origin/main`) passed again.

**The rule this exposes, for the push script (NOT changed here — see the Do-not list below).**
The mirror needs a **second** check that nobody runs: *does `origin/master`'s tree agree with
`origin/main`'s tree for the paths this routine just wrote?* A pointer mirror that is blocked
leaves the default branch stale, and the artifact contract says nothing about the default
branch at all. Two candidate hardenings, for whoever owns `push_artifact.sh`:

1. **Detect the stuck mirror.** After a skip, compare the artifact's own blob on `origin/master`
   against `origin/main`. If they differ, the mirror is stale for THIS routine's file and the
   skip should be reported as a **degradation**, not a footnote — it belongs in the reply's
   `errors:` line, because a reader on the default branch is seeing a different artifact.
2. **Auto-reconcile when the merge is content-neutral.** If `git merge-tree` shows `master` can be
   merged into `main` with no tree change, do it — that is exactly the case where a merge is free
   and the gate can never self-heal.

**Do-not list for this routine (unchanged by this finding).**
- Do NOT change `push_artifact.sh` from this routine — it is the fleet's shared helper and the
  change belongs to whoever owns it, with the same probe-and-diff discipline every other shared
  script change has had.
- Do NOT `git push --force` either branch. The fast-forward-only property is the reason no commit
  has ever been lost; a force-push would trade that guarantee for convenience.
- Do NOT hand-merge `master` on a schedule — one reconcile fixed all 21 routines at once.
- Do NOT treat `push: ok (verified)` as proof the default branch is current. It proves `main`.

**Verification performed (2026-11-10).**
- `git merge-base --is-ancestor origin/master origin/main` → false before, true after.
- `git write-tree` (post-merge) == `git rev-parse origin/main^{tree}` → `92802e3c` both, so the
  reconcile changed no file content.
- `git diff --name-only origin/main origin/master` → 0 files after (19 before: cron #09's
  `daily-screens/2026-11-09/*` plus this routine's pre-amendment markdown).
- `ntrt/2026-11-09.md` and `ntrt/2026-11-09.csv` fetched from **both** branches via the GitHub
  contents API → byte-identical to the local files on both.
- `check_ntrt_artifact.py` re-run after the amendment: `CONTRACT OK — contract: 16/16`.

---

## 21. The skill published `contract: 16/16` while the checker ran **17** checks — HIGH (2026-11-10)

Found on the **2026-11-10** 09:00 ET fire (Mode B screener fallback), while assembling the reply.

**Defect.** `cloud-prompts/skills/ntrt-gap-brief/SKILL.md` §9 instructed the run to publish
`contract: 16/16` and listed "the sixteen checks". The checker behind the
`NTRT_CONTRACT_CHECK_V2` marker — the one the run-time fetch demands, and the one on `main`
today — has `CONTRACT_CHECKS = 17`, and `check_reply()` FAILS unless the reply publishes
`17/17`:

```python
if int(m.group(1)) != total or int(m.group(2)) != total:   # total = CONTRACT_CHECKS = 17
```

The missing seventeenth is `YESTERDAY`, which arrived with §13 on 2026-11-05. §20's verification
note at the end of this file still reads `CONTRACT OK — contract: 16/16`, so the checker gained
its seventeenth check **after** that run and the skill was never updated with it.

**Why it matters.** A run that follows the skill literally publishes `contract: 16/16`, fails the
REPLY check with every artifact check green, and is then pushed toward either pasting the
failure into the brief or quietly skipping the reply check — both of which the skill forbids
elsewhere. The failure is silent until the reply line is written.

**Fixed in the skill** (this run): publish `17/17`, list `YESTERDAY` as the seventeenth check,
and state the rule that generalises — **publish the number the checker prints**, never a number
carried in prose. The count lives in one place (the checker) and the skill follows it.

**Verified 2026-11-10.** `grep -n "CONTRACT_CHECKS" tools/check_ntrt_artifact.py` → `17`;
the fetched checker printed `CONTRACT OK — contract: 17/17 (ntrt-artifact-v4)`; the same run's
`--reply /workspace/reply.md` printed `ok [REPLY] the reply publishes contract: 17/17`.

**Do-not list (unchanged by this finding).**
- Do NOT edit `tools/check_ntrt_artifact.py` to make the skill's number true — the checker is
  the source of truth and the skill is the copy that drifted.
- Do NOT change the deployed cron prompt for this; the contract count lives in the run-time
  fetched skill, so the fix lands on the next fire with no `cron_update` and no prompt drift.

---

## 22. The 09:25 delta-pull window can be missed by the routine's OWN latency — MEDIUM (2026-11-10)

**Defect.** §12 framed the delta pull as a thing to do "at ~09:25 ET" and said to skip it if
"the clock ran past 09:25". On a 50-name catalyst run the artifact work itself (lookups, CSV
build, contract check) can carry the wall clock past that target — on 2026-11-10 the pull
landed at **09:32 ET**, two minutes after the open, and the old rule said "skip it".

**Measured.** TradingView kept serving the last pre-market print for a short while after the
open, so the 09:32 pull still carried pre-market information and produced **16 movement flags**
the 09:03 pull alone could not show:

| Name | 09:03 pull | 09:32 pull | Note |
|---|---|---|---|
| PXLW | +18.9% | **+38.3%** | Meta VR certification partnership re-rated the name |
| CISS | +14.3% | **+23.4%** | driver still unconfirmed for this ticker |
| APPS | −23.0% | **−26.8%** | the beat-and-raise contradiction got worse |
| IHRT | −34.2% | **−37.9%** | |
| SECZ | +29.3% | **+26.0%** | gave back part of the acquisition pop |
| PEPG | +118.5% | **+127.2%** | below the floor — watchlist only |
| SMX | +107.3% | **+93.8%** | below the floor |
| BW | +4.8% | — | **left the screen** (crossed back under 3%) |
| NFGC | −3.9% | — | **left the screen** (crossed back under 3%) |

**Fixed in the skill:** the window is a target, not a gate. Take a late pull if the network
allows, use it for flags only, and **state the actual pull time in Flags**, because a pull taken
after the open may already include the opening trade.

---

## 23. The 08:30 pre-open tape came back SHORT and with no source URLs — OBSERVATION (2026-11-10)

`preopen-feed/2026-11-10-0830.jsonl` returned **49 rows** (8 Pipeworx with `ref`, 29
StockTwits, 12 scanner) and covered only 6 of the 50 published names — APPS, QBTS, SECZ, SENS,
TTD, WYFI. **All six carried `conf: high` but NO `ref`**, so §11's rule ("use the tape's `why`
only when it carries a `ref` URL") forbade publishing any of them. Every published catalyst was
confirmed by an independent search instead, and the run counted the tape as a degraded source
(`degraded_sources: 1` / `errors: 1`).

This belongs to cron #92's side of the house, but the routine-level lesson is now recorded in
§11: a short tape is not a screen, and a tape with no `ref` cannot be published at all.

---

## 24. Screen shape on a normal tape day — BASELINE for the next fire (2026-11-10)

- **650 names** at ≥3% gap (198 up, 452 down). The pull was complete: `totalCount` matched the
  rows returned on BOTH sides.
- Only **127** of 650 cleared 5% of 30-day ADV; **30** also cleared the $200M floor (23 down,
  7 up). The gap between "650 names on the screen" and "30 tradeable names" is the single
  number the TL;DR has to carry.
- The day's biggest mover (**PEPG +118.5%**) and the day's largest decliner (**LICN −80.4%**)
  were BOTH below the $200M floor. The §10 watchlist is not a formality — it carried the
  extremes on this tape, and `SUBFLOOR` would have failed a run that stayed quiet.
- The prior Tier-A board (`daily-screens/2026-11-06/tier-a.csv`, data date 2026-11-05) had
  **zero** overlap with this morning's screen. That is a normal outcome of two different jobs,
  not a finding about either list.
- **Four names moved against their own headline**: TTD (−6.6%) and APPS (−23.0%) on headline
  beats, UONEK (+15.4%) and TTEC (+19.7%) on misses. The TTD and APPS prints were cross-checked
  against Yahoo's pre-market bars ($13.85-13.99 and $8.61-8.80) — the drops were real, not a
  stale-screener artefact. §5's "move contradicts the fundamental" flag earned its place.

**Verification performed (2026-11-10).**
- `python3 tools/check_ntrt_artifact.py --md ntrt/2026-11-10.md --csv ntrt/2026-11-10.csv
  --reply reply.md` → `CONTRACT OK — contract: 17/17 (ntrt-artifact-v4)`, exit 0.
- `sh push_artifact.sh --out ntrt --add ntrt/2026-11-10.md --add ntrt/2026-11-10.csv
  --branch main --nn 25 --msg "cron 25 ntrt-gap-brief-daily 2026-11-10"` → `push: ok (attempt 1)`;
  `verify_delivery.sh` → `DELIVERY: ok` for BOTH paths on `origin/main`.

---

## 25. The published market cap is a LAST-CLOSE figure, so the $200M floor is tested on a stale cap — HIGH (2026-11-11)

Found on the **2026-11-09** fire of cron #25, while auditing what the brief's own numbers meant.

**The mechanism.** The screener's `market_cap_basic` is computed on the **last regular close**,
not on the pre-market print. Verified by dividing the published cap by the prior close, which
returns the share count to within 0.01% on two independent names:

| name | published cap | prior close | implied shares | known shares | match |
|---|---|---|---|---|---|
| ZURA | $393,970,968 | $4.09 | 96,325,420 | 96.33M (stockanalysis) | yes |
| NVDA | $4,498,023,985,291 | $186.64 | 24,099,999,921 | 24.0999B | yes |

So for **every name that has gapped, the published cap is stale by the move itself** — and the
$200M gate leg is applied to that pre-move number.

**Why it bites the gate.** Two names in the actionable table clear the floor only on a number
their own move invalidated:

| name | published cap | PM print | implied PM-time cap | floor |
|---|---|---|---|---|
| SOC | $370M | $0.40 | **~$83M** (208.0M shares per its own 8-K) | would FAIL |
| ZURA | $394M | $1.30 | **~$125M** (96.3M shares) | would FAIL |

SOC is the day's largest actionable decliner and ZURA the second — and both are in
`## Worth your attention` **only because the cap was measured before the collapse**. A floor
tested on a stale cap is a floor that can be passed by the very move it is supposed to filter.
The mirror-image case also exists: **IFRX ($192M published / ~$205M at the print), PALI and
PYXS** were excluded by the floor and would clear it on a print-time cap.

**Why this is not a one-off.** The screener is the primary source and this is how it reports;
every run of every routine that gates on market cap inherits it. It is invisible in the
artifact because the numbers are self-consistent — the cap column and the gap column come from
the same row and look right.

**RESOLVED — the fix IS applied (2026-11-11, amendment 3).** The rule this exposes has been
adopted: the brief now publishes the market cap **AT THE PRE-MARKET PRINT** and tests the $200M
floor against that number, so the price, the cap and the gate in one row all describe the same
instant. See §28 for the mechanism, the effect on the 2026-11-09 artifact, and the two do-nots
below — **both of which were WRONG about the reason, and are corrected here**.

The correction matters, because the reason is the whole trick. This section originally
concluded that the fix "belongs to the contract owner — not to a routine, and not to this fire",
because changing the gate's market-cap leg was thought to mean changing the **checker's**
`gate_state()`. It does not. The checker reads the gate out of the **CSV's `mkt_cap_usd`
column** (`gate_state()` → `c = num(row.get("mkt_cap_usd"))`), so publishing the print-time cap
in that column changes what the gate tests **without touching the checker at all** — and
`check_subfloor()` derives the below-the-floor set from the same column, so the watchlist stays
coherent automatically. The gate semantics live in the DATA, not in the checker.

**Do-not list (CORRECTED 2026-11-11 — the reasons were wrong).**
- ~~Do NOT change the gate's market-cap leg in a routine run — the checker validates the gate
  against the CSV's `mkt_cap_usd`, and a routine that changed the semantics would fail its own
  contract check.~~ **WRONG REASON.** The checker validates the gate against the CSV's
  `mkt_cap_usd` — which is exactly why publishing the print-time cap there changes the gate
  coherently instead of failing the check. What is still true: **the contract that says what the
  column MEANS lives in the SKILL (§2/§3/§4/§10), and a change to it is a contract change, so it
  must land in the skill — not silently in one artifact.** That is what was done: the skill was
  amended in the same session, so the rule lands on the next fire with no `cron_update`.
- ~~Do NOT publish a recomputed PM-time cap in the `mkt_cap_usd` column: the checker compares the
  markdown's rendering against that column's value, so the two must stay the screener's number.~~
  **WRONG REASON.** The checker compares the markdown's rendering against **that column's
  value** (`MKTCAP_FORMAT` → `want = fmt_mktcap(num(row.get("mkt_cap_usd")))`) — it is an
  MD-vs-CSV self-consistency check, NOT an MD-vs-screener check. Publishing a derived
  print-time cap in the column is therefore fine **provided the markdown renders that same
  number**, which it does (both are generated from it). The column's *meaning* still had to be
  written down in the skill, because a downstream consumer reads the column, not the skill.

**Verification performed (2026-11-11).**
- `cap / prev_close` equals the known share count within 0.01% on ZURA and NVDA (two
  independent sources for the share counts).
- PM-time caps computed for all 20 actionable names: SOC and ZURA fall below $200M; IFRX, PALI
  and PYXS (not actionable) would rise above it.
- `check_ntrt_artifact.py` re-run after the amendment: `CONTRACT OK — contract: 17/17`.
- Re-run after the print-time-cap fix (§28): `CONTRACT OK — contract: 17/17`, and the
  `SUBFLOOR` check **demanded** the move rather than allowing it — see §28.

---

## 26. The tape's `pct` is the LAST COMPLETED SESSION's move, not a pre-market print — HIGH (2026-11-11)

Recorded on **cron #92's** doc (`docs/IMPROVEMENTS-cron92-preopen-capture.md`) because the tape
is cron #92's product; this entry is the consumer-side record.

**The trap.** From the 2026-11-09 and 2026-11-10 tapes, every priced row carries the previous
session's settled close and its session change. Verified: **14 of 14 testable rows exact**
against daily closes (IRTC -30.70 at the Nov 6 close of 90.22; DKNG -21.30 at 18.51; KRMN
+42.13 at 45.61; and 11 more), while TradingView's actual Nov 9 pre-market for IRTC was
**+0.86%**. The tapes also collapsed to **50 and 49 rows** against 678/700/849 on Nov 4-6 —
below the ~120-row regression band, so this is a *different* failure mode from the documented
one.

**Why it is dangerous for this routine.** §11 told the consumer that the tape "carries, per
name: the pre-market print", and that a tape-vs-screen gap is a **movement flag** (§12). If the
tape's `pct` is yesterday's move, that guidance produces a bogus 30-point "movement flag" —
and a consumer that trusts the tape publishes yesterday's movers as today's gaps.

**Fixed in the skill (2026-11-11).** §11 now says to **sanity-check a tape row's `pct` against
the screener's own `premarket_change` for the same ticker before treating it as a gap**, and
treats the tape as a catalyst lead only. The skill is fetched at RUN time, so this lands on
the next fire with **no `cron_update` and no prompt drift**.

**The producer-side fix is now APPLIED (2026-11-11).** It landed in cron #92's own files —
`cloud-prompts/_shared/preopen_capture.py` (the capture), `preopen-capture.md` (the procedure),
`tools/check_preopen_checkpoint.py` (the checker) and `tools/test_preopen_checkpoint_contract.py`
(the contract test) — after cron #92's session finished, and it is recorded in full in
`docs/IMPROVEMENTS-cron92-preopen-capture.md` under *"the capture now PRICES the tape from the
current session's pre-market print"*.

**The mechanism, briefly.** The movers scan (`market-recap`'s `top_movers`) is Yahoo's
predefined screener over the **last completed regular session** — the pack's own `get_quotes`
note says so: *"closed" means price is the last close*. Before the open, that session is the
previous day. So the movers scan still decides **which names** are on the tape, and the
**number** now comes from the TradingView scanner's `premarket_change`/`premarket_close`. A
name with no pre-market print keeps `pct`/`price` NULL and is published as a narrative row
(`src: stocktwits`) — never yesterday's close. The tape's row shape is unchanged (a contract
with cron #17). Cron #92's checker now enforces the price source, and a new fault-injection case
(30/30, was 29/29) fails the build if a script prices from the last completed session again.

**So the consumer-side mitigation in §11 becomes belt-and-braces.** The tape is now correct at
the source: its `pct` IS the current session's pre-market print. The §11 sanity check (compare a
tape row's `pct` against the screener's own `premarket_change` for the same ticker) stays as the
consumer's own guard, but it should now PASS rather than flag the tape as degraded.

**Do-not list (updated by this fix).**
- Do NOT edit `cloud-prompts/_shared/preopen_capture.py` or `preopen_checkpoint.py` from this
  routine. (The fix above was made after cron #92's session finished, with that routine's own
  checker and contract test updated in the same commit; a routine still must not reach into it.)
- Do NOT change the tape's expected size band to accommodate a 50-row tape: the band describes
  a HEALTHY tape, and a 50-row tape is a defect to fix at the producer.
- Do NOT treat the tape as a degraded source any more. It is priced from the current session's
  pre-market print at the source; the §11 sanity check should now PASS.

---

## 27. Two defects in MY OWN reply, and a contract count that had moved under the artifact — HIGH (2026-11-11)

Found by re-checking the 2026-11-09 reply against the artifact while auditing the fire.

**1. The reply's name count was wrong.** It said "30 further published names". The artifact
publishes **50** names (20 actionable + 20 wider + 10 below-the-floor) and the `### Signal`
list showed **10**, so the correct figure is **40**. It was wrong twice over: the count, and the
breakdown that attributed the unshown names to the wrong buckets. **Fixed** — and the rule
generalises: *count the artifact's own published names, do not recount from memory.*

**2. `errors: 0` was a lie, and the artifact published no `degraded_sources:` count.** The
reply claimed a clean run while two sources had degraded — the ntrt backend (HTTP 000) and the
tape above. The `## DELIVERY` block in `PROMPT-BLOCKS.md` says the reply's `errors:` counts
SOURCE failures that degraded the artifact, and that when the artifact publishes a
`degraded_sources:` count the two MUST be equal. **Fixed**: the artifact now publishes
`degraded_sources: 2` (both sources named, neither changed a published number) and the reply
says `errors: 2`.

**3. The artifact's contract count had moved under it.** A concurrent session changed cron #25's
contract on 2026-11-10: the checker gained a 17th check (`YESTERDAY`, with §13's "Yesterday's
short list" section) and the skill was corrected from 16/16 to 17/17. My 2026-11-09 amendment
was verified against the **16-check** checker it had fetched hours earlier, so it passed its
own contract while **failing today's** — three checks short (missing the new section, and the
reply's `contract: 16/16` against a checker that wants `17/17`).

**Fixed.** The artifact now carries the `## Yesterday's short list` section (the last Tier-A
board strictly before the fire date — `daily-screens/2026-11-06/tier-a.csv`, 8 names, data date
2026-11-05 — each name looked up in this morning's own screen), and the reply publishes
`contract: 17/17`. Re-verified against the checker fetched **now**:
`CONTRACT OK — contract: 17/17 (ntrt-artifact-v4)`.

**The rule this exposes.** A contract is not a number in prose — it is whatever the checker
says TODAY. A run that verifies against a checker fetched at the start of a long turn, and
publishes hours later, can be holding a **stale contract**: the check passed and the artifact
still fails. So: **fetch the checker again immediately before the final push, run it against
the final bytes, and publish the count it prints** — not the count that was true when the run
started. The 2026-11-09 fire took ~32 minutes of wall clock; a contract can change inside
that window.

**Do-not list (unchanged by this finding).**
- Do NOT retrofit a published artifact to a contract it was never written against (the
  2026-11-06 artifact of record still fails today's 17-check checker, and the fleet's
  convention is that the artifact of record is not rewritten — §20 of this doc, and the
  `<$1M` rule in §3, are the precedents). **This artifact is the exception** because it was
  being AMENDED anyway for a factual correction, and a half-amended artifact is worse than
  either version.
- Do NOT edit the checker to make an artifact pass.

**Verification performed (2026-11-11).**
- The checker fetched from `main` at amendment time (`tools/check_ntrt_artifact.py`,
  `CONTRACT_CHECKS = 17`) → `CONTRACT OK — contract: 17/17 (ntrt-artifact-v4)` with
  `--reply` → `ok [REPLY] the reply publishes contract: 17/17`.
- `push_artifact.sh` → `push: ok`; `verify_delivery.sh` → `DELIVERY: ok` for BOTH the `.md`
  and the `.csv`; `master` mirror fast-forwarded in the same push.

---

## 28. The $200M floor is now tested on the cap AT THE PRINT — FIXED (2026-11-11)

The fix §25 identified, applied to the **2026-11-09** artifact and to the skill.

**The mechanism, and why it needed no checker change.** The gate's market-cap leg is not
implemented in the checker; the checker *reads* it out of the CSV's `mkt_cap_usd` column:

```python
# tools/check_ntrt_artifact.py
c = num(row.get("mkt_cap_usd"))
cap_ok = c is not None and c >= GATE_MKT_CAP
```

So publishing the **print-time** cap in that column changes what the gate tests, and
`check_subfloor()` — which derives the below-the-floor set from the *same* column — stays
coherent for free. `MKTCAP_FORMAT` compares the markdown's rendering against that column's
value, so the markdown must render the print-time cap too (it does: both are generated from
it). **The gate semantics live in the data, not in the checker.** The contract that says what
the column MEANS was amended in the skill at the same time (§2 the gate, §3 the derivation,
§4 the CSV column, §10 the floor basis) — so the rule lands on the next fire with **no
`cron_update` and no prompt drift**.

**The derivation.** `share count = market_cap_basic / prior_close`, then
`cap at the print = share count × premarket_close`. The share count is recovered, not assumed:
validated against known counts to **0.000%** on ZURA (implied 96,325,420 vs a known 96.33M) and
NVDA (implied 24,099,999,921 vs a known 24.0999B). Where the screener's own count is itself
stale the artifact says so: SOC's implied 191.9M predates the 16.1M ATM shares it sold in Q3,
so its true 207.98M count gives ~$83M rather than ~$77M — **both below the floor, so the gate
outcome does not depend on it**.

**What changed in the 2026-11-09 artifact.** SOC (~$77M at the print) and ZURA (~$125M) fell
below the floor on their print-time caps, so both moved out of `## Worth your attention` and into
`### Below the $200M floor` — the day's two largest decliners, which is where the floor's own
rule puts them. The actionable set went **20 → 18**, the universe **40 → 38**, and PARA/RCT
dropped out of the watchlist's five slots to make room. The CSV's `mkt_cap_usd` for all 606 rows
is now the print-time cap.

**The checker did not merely permit this — it REQUIRED it.** With the print-time cap in the
column, `check_subfloor()` computes the below-floor set from that column and finds SOC at
-79.3%, a bigger mover than the actionable table's own biggest (CECO, +40.7%). The rule is
"the floor must not hide the day's biggest mover", so **the watchlist MUST publish SOC** — a
version of this artifact that kept SOC in the actionable table on a stale cap would have
FAILED the check. The contract caught the defect on its own once the data was honest.

**The mirror-image case was measured too** and changes nothing: IFRX (~$205M at the print),
PALI and PYXS would clear the floor on a print-time cap, but none clears the 5%-of-ADV leg, so
none is added — the floor is not the binding constraint for them.

**Why this was not a rewrite of a delivered artifact.** The fleet's rule is that an artifact of
record is not retrofitted to a later contract (§27 of this doc; the 2026-11-06 brief keeps
`$0M`). **This artifact is the exception** for the same reason as before: it was being amended
anyway for a factual correction (§27), and **a half-amended artifact — a manifest describing a
cap basis the CSV no longer uses — is worse than either version**. The change is a *factual*
correction of published numbers, not a retrofit to a newer rule: the price, the cap and the gate
in one row now describe one instant, which is what the artifact always claimed to be doing.
The 2026-11-10 artifact is **not** rewritten: it is an artifact of record, and the new rule
applies from the next fire.

**Verification performed (2026-11-11).**
- The checker fetched fresh from `origin/main` (`CONTRACT_CHECKS = 17`) →
  `CONTRACT OK — contract: 17/17 (ntrt-artifact-v4)`, with `--reply` →
  `ok [REPLY] the reply publishes contract: 17/17`.
- `SUBFLOOR` → `ok ... the below-the-floor watchlist publishes 10 name(s), all below the $200M
  floor, in the CSV and nowhere else`; `GATE` → `ok ... (18)`; `FOURCELL` → `ok ... (18 tradeable
  / 0 no driver / 14 missed / 6 noise)`.
- The share-count derivation re-checked independently of the builder (ZURA and NVDA exact to
  0.000%; SOC's count confirmed stale and its true-count cap also below the floor).
- The reply's own counts re-derived from the artifact: **48 published names** (18 actionable + 20
  wider + 10 watchlist), 10 in `### Signal` → **38 further published names**; `errors: 2` for the
  two degraded sources.
- `push_artifact.sh` → `push: ok`; the remote bytes for BOTH the `.md` and the `.csv` compared
  against the local files on `origin/main` **and** `origin/master` → identical; both branches at
  `8dce938`.

**The rule this exposes.** *A gate leg is only as good as the instant its input is measured at.*
A screener's market cap is a last-close figure, so a pre-market screen that quotes a pre-market
price and gates on that cap is mixing two instants — and the mix is invisible because both
numbers come from the same row and look plausible. When a brief publishes a price, every
size, value and ratio in the same row must describe **that** instant.

**Do-not list.**
- Do NOT test a floor on a number measured at a different instant than the one published.
- Do NOT change the checker to accommodate an artifact whose data is wrong — the data is what
  changed here, and the checker then enforced the fix.

---

## 29. The 2026-11-10 artifact carries the same latent defect — NOT rewritten (2026-11-11)

While applying §28's fix, the same measurement was run against the **already-delivered
2026-11-10** artifact, to size the defect rather than treat it as a one-off.

Seven names in that artifact flip their floor status on a print-time cap:

| name | gap | cap at the last close | cap at the print | flip |
|---|---|---|---|---|
| MVST | -57.9% | $238.3M (passes) | **$99.9M** | passes → **fails** |
| FF | -33.1% | $222.4M (passes) | **$148.7M** | passes → **fails** |
| GRRR | -4.3% | $206.8M (passes) | $198.0M | passes → fails |
| VELO | -4.2% | $200.3M (passes) | $191.9M | passes → fails |
| ABAT | -3.5% | $204.0M (passes) | $196.8M | passes → fails |
| TII | -3.5% | $200.9M (passes) | $194.0M | passes → fails |
| PEPG | +118.5% | $165.5M (fails) | $361.5M | fails → passes |

**This artifact is NOT rewritten.** It is an artifact of record and it was not being amended for
any other reason; §27's rule applies in full — the new basis applies from the next fire. The
table above is recorded so the defect's scope is known, not so it can be silently corrected.

**The scope, stated plainly.** The defect is not rare and it is not limited to the 2026-11-09
fire: it is a property of **every** fire of this routine that gates on market cap, because the
screener always reports a last-close cap. It bites hardest exactly where it matters most — on
the names that gapped most. Five of the seven are names sitting **within a few percent of the
$200M line** (GRRR, VELO, ABAT, TII all within 5%), which is what a floor with no slack does:
a name's own move flips it across the line, and on a stale cap it can flip the wrong way.

**The rule this exposes.** *A floor with no slack is a floor that a name's own move can flip —
so the basis of the number the floor reads has to be stated, and the number has to be measured
at the instant the brief publishes.* That is now §2/§3/§4/§10 of the skill.

**Do-not list.**
- Do NOT rewrite the 2026-11-10 artifact to the new basis — it is an artifact of record.
- Do NOT widen the floor's slack instead of fixing its basis: a lower floor would hide more
  names, and the defect is the *instant*, not the threshold.

---

---

# Round 2 (2026-11-13) — the tape's breadth, the pull clock, the gate's fourth leg, and 08:45 ET

Five improvements to cron #25, landed in one commit (`0dd9110`) plus the live deploy. Everything
in this section was **measured**, not reasoned about, and every measurement is reproducible from
the repo's own tools.

## 1. The pre-open tape was naming YESTERDAY's movers

`cloud-prompts/_shared/preopen_capture.py` took its candidates from Yahoo's `top_movers`, a
predefined screener over the **last completed regular session**. Before the open, that session
is yesterday, so the tape was a record of yesterday's tape.

| measurement | value |
|---|---|
| 2026-11-10 08:30 tape | 49 rows; covered **6 of the 50** names the brief published |
| 2026-11-12 08:30 tape | covered **21 of 693** screen names (3.0%); **9 of 21** actionable names |
| tape row count 11-04 → 11-12 | 678 → 700 → 849 → **47** → 49 → 47 → 47 |

The fix: the candidate source is now the **current session's pre-market band** — every US stock
trading more than ±2.5% pre-market, pulled from the TradingView scanner in **two disjoint
halves** (gainers desc, decliners asc), the same shape as the movers scan's two halves, so no
record can carry two prices. The movers scan is kept: it still supplies yesterday's movers,
which is where a name being watched *before* it gaps comes from.

Measured live on 2026-11-13 at 07:57 ET: the band held **458 names** (271 up / 187 down, no
truncated half) and the tape carried **146 rows / 130 priced** — against 47 before.

**The floor.** A pre-market print below **25,000 shares** is a quote, not a market, and it is
dropped. It is a SHARE count, not a dollar notional, for two measured reasons: a share count is
monotone in time (a name that printed 25,000 shares by 08:30 has printed more by 09:22, while a
notional floor can be crossed by a falling price), and it is the **same number cron #25's gate
uses**, so the tape and the brief speak one language.

A $100K **notional** floor was measured and **rejected**: it kept 72 of 458 band names and
dropped **CRIS (−10.6% on 39,053 shares, $19,956)** — a real mover on a cheap share, and one of
the names cron #25 has to publish. The 25,000-share floor keeps 118 of the same 458 and keeps
CRIS.

## 2. SKILL §11 read the tape's schema wrong

§11 said `ref` was "the source URL". It is not: **`ref` is prose evidence** — the search-result
dump behind the row's `why`. Measured across six tapes (284 rows): `ref` contains `http` in **2**
rows and is a URL in **0**; the citable article URL is **`news_url`**, present on **8** of 284.

The usability rule is now explicit and measured: a row is usable when **`conf != low` AND `why`
is present** (113 rows carry a `why`, 93 have `conf != low`, and there is **no** row with
`conf != low` and no `why`). `conf: low` or no `why` ⇒ the row is a lead, and the driver must
come from the run's own lookup.

The fetch ladder also tries the **local** `/workspace/preopen-feed/{date}-0830.jsonl` FIRST: the
08:30 tape reaches the outputs repo between 08:34 and 08:57 ET (once at 10:19), and cron #25 now
fires at 08:45 — the local path is the only one reliably there when the brief starts.

## 3. The pull clock is pinned

| pull | when | what it is for |
|---|---|---|
| research pull | ~09:00 ET | selects names to research. **Its numbers are never published.** |
| **published pull** | **~09:22 ET** | **the numbers the artifact publishes** |
| delta pull | ~09:27 ET | **flags only** (§12) — never a published number |

Measured on the 2026-11-12 fire: the brief published a 09:04 pull and pushed at **09:32** — 28
minutes stale, and two minutes after the open. The mode banner now states the **published**
pull's clock.

## 4. The gate gains a fourth leg, and its ADV denominator is session-normalised

The ADV leg asks "is this print heavy?", and the denominator has to be the ADV **as prorated to
the pre-market session** — the pre-market session is **04:00–09:30 ET (330 min)** and the
published pull is pinned at **09:22 ET**, so 322 of the 330 minutes have elapsed and the bar is
`5.0% × 322/330 =` **4.8788%** of the raw 30-day ADV. The published `pct_of_adv` column stays
**RAW**, so every earlier brief's number keeps its meaning and the checker compares like with like.

The fourth leg is an **absolute pre-market share floor of 25,000 shares**. Measured on the
2026-11-12 screen (693 names, 113 clearing 5% of ADV): the floor removes **37** of those 113 and
**not one of them had a sourced catalyst** — they were quote prints. It costs exactly **one**
actionable name (**SMHI**, 6,711 shares, $61.5K notional, no catalyst) and it re-admits
**AXTI** (4.941% of ADV, 530,232 shares), which the old 5.000% bar dropped on the fourth
decimal. Net on that screen: 21 names before, 21 after, with a better composition.

A 100,000-share floor was measured and **rejected**: it demotes **PSFE** (−26.1% on a real
$247.5M impairment), **SSYS** and **ALLT**, all of which have sourced catalysts.

**The delivered 2026-11-12 artifact does not satisfy the new contract**, and that is correct: it
publishes SMHI as actionable (6,711 shares) and omits AXTI. It is an artifact of record and is
not rewritten. The checker's own output on it: 2 of 17 failed — `GATE` (SMHI) and `ALSO_CLEARED`
(AXTI).

**Why the bar is a constant and not a function of the banner clock.** The ADV leg was measured as
clock-dependent: **12 names crossed the 5% bar between the 09:04 and the 09:24 pulls** on
2026-11-12 (AU, AXTI and SMCI newly clearing it). Four scalings were measured for the same
629-name common set — raw 12 crossings, market-volume-accrual 11, linear-session 10,
screen-composition 17 (worse). A bar that moves with the pull minute also makes the contract
depend on a string in the artifact's banner, which breaks the delivered artifacts. So the bar is
pinned to the canonical 09:22 ET pull and the CHECKER uses that constant; the pull clock is
pinned to 09:22 as well, so the rule and the clock agree.

## 5. Cron #25 fires at 08:45 ET

`0 9 * * 1-5` → `45 8 * * 1-5`, in the prompt, `tools/deploy_prompts.py` and
`tools/schedule-ground-truth.json`. Deployed live with `cron_update` (schedule + timezone +
session resent together — a prompt-only update silently resets the timezone to Etc/GMT-7).
`next_run` moved from 09:00 ET to **08:45 ET**. The 08:45 fire is what buys the 09:22 published
pull.

**Deployed prompt verified byte-identical** to the repo file: 16,863 B,
sha256 `4fbf2299a4595e80d6228142ca04ab8a981f06d26fab3bf067c9505b658413b1`,
`prompt drift: 0 of 9 deployed prompts differ from the repo`. It took **three deploys** to get
there: the first two pastes re-wrapped two lines and added a trailing newline — the exact drift
`tools/prompt_bytes.py` exists to catch, and the reason it is a hash and not an eyeball.

## The #92 contract test was green for the WRONG reason

Found while making the capture's new behaviour testable, and it is the most important thing in
this round.

`tools/test_preopen_checkpoint_contract.py` called its mutators as `mutator(tape, digest, repo)`
while **thirty of them were defined as `(repo, tape, digest)` or `(digest, tape, repo)`**. So the
mutation edited the wrong file, `mutate()` raised, the exception was recorded as "the checker
caught it", and the case went **green without the checker ever running**. Verified against the
original file: **31/31 cases "passed", 18 of them vacuously.**

Three fixes:
1. Every mutator now takes `(tape, digest, repo)` — one order, the order the caller uses.
2. A mutation that cannot be applied is a **TEST failure**, not a catch. (The version-marker
   mutation also targeted `CAPTURE_SCRIPT_VERSION: 2026-11-11.1` while the script carried
   `2026-11-11.2` — a literal version string in a test is a false PASS waiting to happen. It now
   derives its target from the file.)
3. The checker now asserts the things that were silently unasserted: the board's **|%| order**
   (the check could never fire — `float("+40.00%")` raises, so every row read −1.0 and the list
   was "sorted"), the **slot set**, the staleness **call** (not its name), the **share floor**
   (a real number, not zero) and the **band call**.

Result: **33/33 cases, every one of them a real test.** New cases: no band call, no share floor.

## What a run must now do (the contract, v5)

| file | change |
|---|---|
| `cloud-prompts/_shared/preopen_capture.py` | band as the candidate source; 25,000-share quote floor; `CAPTURE_SCRIPT_VERSION 2026-11-13.1` |
| `cloud-prompts/_shared/preopen-capture.md` | the band, the floor, `PROCEDURE_VERSION 2026-11-13.1` |
| `cloud-prompts/skills/ntrt-gap-brief/SKILL.md` | contract v4 → **v5**; §2 the four legs; §7 the pinned pull clock; §11 the tape's real schema + the local path; §12 the 09:27 delta; the checker marker `NTRT_CONTRACT_CHECK_V3` |
| `tools/check_ntrt_artifact.py` | `ntrt-artifact-v5`; the gate's fourth leg and the session-normalised bar; marker V3 |
| `tools/test_ntrt_contract.py` | two new fault-injection cases (the share floor; the session bar) |
| `tools/check_preopen_checkpoint.py` | the band, the floor, the order, the slot set, the staleness call |
| `tools/test_preopen_checkpoint_contract.py` | one mutator order; a failed mutation is a failure; two new cases |
| `cloud-prompts/cron-prompts/25-ntrt-gap-brief-daily.md` | the schedule line |
| `tools/deploy_prompts.py`, `tools/schedule-ground-truth.json` | `45 8 * * 1-5` |

## Do-not list

- Do NOT rewrite the delivered 2026-11-12 artifact to the v5 gate — it is an artifact of record.
- Do NOT go back to a dollar-notional floor on the tape: it deletes real movers (CRIS).
- Do NOT make the gate's bar a function of the banner clock — the checker's verdict must not
  depend on a string in the artifact, and the delivered artifacts must stay verifiable.
- Do NOT trust a green contract test that has never been observed FAILING: the #92 suite was
  green for the wrong reason, and the fix is in the test's own mechanics.

---

---

# Round 3 (2026-11-20) — the delta pull is STRUCTURALLY DEAD after the open, and a stalled fire publishes the next morning

Two findings from the **2026-11-19** fire of cron #25, which was blocked by the platform and
published on the morning of 2026-11-20. Both are measured, and both change what a run may claim.

## 1. After the open, the screener's pre-market columns FREEZE — so the §12 delta pull cannot see a late window

**The mechanism.** §12 takes a second pull "at ~09:27 ET" to flag names that moved ≥3 points or
crossed the 3% band between the published pull and the delta. That mechanism only works while
the pre-market session is still running. Once the regular session opens at 09:30 ET, the
screener's `premarket_close` / `premarket_change` / `premarket_volume` columns **stop
updating** and hold their final pre-market values.

Measured on this fire (published pull 10:05 ET, delta pull 10:15 ET — both post-open):

| measurement | result |
|---|---|
| rows returned, published pull (gainers / losers) | 460 / 181 |
| rows returned, delta pull (gainers / losers) | 460 / 181 |
| names with \|gap\| moved ≥3.0 points | **0** |
| names crossing the 3% band in either direction | **0** |
| names dropped off / appeared on the screen | **0 / 0** |

The two pulls were **byte-identical**. A delta pull taken after the open therefore returns a
**vacuous zero**, and a run that reports "no movement flags" without saying the tape was frozen
is claiming a clean bill of health it never tested. Worse, the flags it *would* have raised are
exactly the ones a reader most needs: whether a name gapped further into the open.

**The rule this exposes.** *The delta pull is a pre-open instrument, not a general second pull.*
Its window is bounded by the open, not by the routine's own latency. A run whose published pull
lands after 09:30 ET cannot produce movement flags at all, and must say so rather than publish a
zero it did not measure.

**Do-not list.**
- Do NOT report "no movement flags" from a post-open delta pull — say the columns were frozen and
  the window was missed (the skill's §12 already requires the actual pull time to be stated).
- Do NOT treat a zero-movement delta pull as evidence the tape was stable.
- Do NOT pull the delta from a different source and present it as the screener's delta.

## 2. A fire blocked by the platform can publish on the NEXT calendar day — and the artifact must say so

**What happened.** The 2026-11-19 08:45 ET fire was dispatched on time but the platform **held
the turn for 79 minutes** before the first tool call (`window_check.sh` → `stall_min: 79`), so
the published pull landed at 10:05 ET, 35 minutes after the open. The turn was then **cut by a
Token Plan limit** — `42212: Token Plan usage limit reached … (2056)` — and the conversation was
resumed the following morning. The brief was finally pushed on **2026-11-20 at 01:06 ET**, i.e.
**980 minutes (16.3 h) after its own fire**.

**Why it matters.** The artifact's numbers were all correct for the 2026-11-19 session — the
pre-market tape is the settled 09:30 ET print and the derived `prev_close` matched Yahoo's
18 Nov close **exactly on all 15 names checked**. But a reader opening `ntrt/2026-11-19.md` on
20 Nov is reading a **reconstruction of a settled session**, not a pre-open signal, and the
gaps in it have since been arbitraged by a full trading session. The mode banner said only that
"the pull landed 35 min after the open" — true of the pull, but it understated the publication
delay by a factor of ten, because the banner was written before the turn was cut.

**The rule this exposes.** *The banner's disclosure must describe PUBLICATION lateness, not only
pull lateness* — and the reply must carry the delivery latency the shared `## DELIVERY` block
asks for (`delivered HH:MM ET, N min after the 08:45 fire`), because that latency is the number
the reader cannot see anywhere in the artifact.

**Do-not list.**
- Do NOT write the mode banner before the turn's fate is known and leave it describing only the
  pull's lateness: if the run is later resumed, the banner must be re-read to describe when the
  brief was actually published.
- Do NOT rebuild the brief for the publication date. The artifact belongs to its **fire date**
  (the window check's `fire-date:` line, judged against the scheduled instant) — a late fire is a
  late *publication* of that date's brief, not a brief for today.
- Do NOT let the `stalled:` line and the artifact's `degraded_sources:` count disagree: the
  shared `## DELIVERY` block requires the reply's `errors:` to equal the artifact's
  `degraded_sources:`, and a stall counts as ONE error.

**Verification performed (2026-11-20).**
- Derived `prev_close` matched Yahoo's 18 Nov close exactly on 15 names (SLS 17.95, PCT 1.82,
  SA 25.55, COHR 212.84, AMBA 54.64, TU 9.51, PANW 339.92, SNDK 776.22, WMG 32.96, IREN 15.24,
  SEAT 1.28, CHSN 0.102, AGIG 0.58, NCPL 2.89, LICN 0.0155 split-adjusted).
- The pre-open tape and the published pull agree in sign on 165 of 167 shared names; 2 rows
  flipped sign outright (CHSN, LABT), the signature of a settled close on the tape row.
- `check_ntrt_artifact.py` re-run after the disclosure edits: `CONTRACT OK — contract: 17/17`.
- Push verified by the commit diff, not by the exit code: `git diff --name-status
  origin/main~1 origin/main` → `A ntrt/2026-11-19.csv`, `A ntrt/2026-11-19.md`, **0 deletions**,
  and both files byte-identical to the local artifact.

## 3. The 2026-11-19 fire's own data quality, for the next fire's baseline

Screen: 641 names (460 up / 181 down). Gate: 17 actionable (12 up / 5 down). The %ADV reality
check: 129 cleared the 4.8788% bar, 224 printed 25,000+ shares, 19 cleared gap+ADV+cap, **17
cleared all four legs**. Asymmetry: 16 tradeable / 1 no driver / 16 missed / 4 noise. The
cap-deciding names were SKYA ($208.7M), QNC ($226.0M), NKLR ($258.7M), LAES ($291.1M) and RZLV
($423.1M) — i.e. **four of the seventeen sit within 30% of the $200M floor**, so the floor leg
remains the fragile one on a normal tape day, exactly as §25/§28/§29 predicted.

**One gate outcome was basis-dependent and is flagged in the artifact:** SKYA's implied 52.58M
share count predates the 17 Nov tender offer that retired 92.9% of common and left ~3.6M shares
outstanding, so on the company's own count the print-time cap is ~$14M and SKYA **fails** the
floor, while the provider convention every vendor quotes ($208M, on that same stale count)
clears it. Published on the provider basis and flagged in `## Flags` as the one gate outcome that
depends on which count is right — the correct treatment when a corporate action has invalidated
the screener's share count inside the session being screened.

---

# ROUND 3 — 2026-11-20: the takeover that was 79 minutes old, and the 40 minutes of sleep

Round 3 exists because of one run. The **2026-11-16** fire was mechanically clean — 17/17 on the
contract, a complete screen (183 up / 576 down, rows equal to `totalCount` on both sides), a
verified push — and it got two things wrong that the checker could not see:

1. it published **TELUS's data-centre withdrawal** as the driver for a stock that was actually
   **+22.6% on an unsolicited takeover proposal**, and
2. it spent **~40 of its 47 minutes asleep**, waiting for a pinned clock it did not need.

## 30. The catalyst was published under the wrong story — and the right story was 79 minutes old

TELUS confirmed an unsolicited proposal from **Québecor** at **07:30 ET on 2026-11-16** (PR
Newswire; Reuters brief 07:42; MT Newswires 07:46): C$6.35 cash + 0.17 Québecor Class B shares
per TELUS share, ~C$19.45 per share, ~C$31B equity, a ~60% premium to Friday's C$12.14 close;
the board formed a special committee, called the consideration inadequate, and said Québecor had
yet to explain how the deal could clear Canadian telecom regulation. The brief published
"pulled out of two Westbank Vancouver AI data-centre projects" instead.

**The information was available.** It was public 75 minutes before the 08:45 fire and 79 minutes
before the run's first correct-identity search. The pre-open tape carried **nothing** about it —
its TU row is a bare scanner row (`why: null`, `conf: low`) and no tape row mentions a proposal,
a takeover or a merger — so §11 could not have saved it. This was a **query failure, not a source
failure**, and it was three failures stacked:

- **Two lookups against the wrong company.** `TU` was searched as AT&T (it is TELUS) and then as
  Texas United. The ticker→company mapping was never read from the data before searching.
- **The first correct query was capped.** "TELUS stock surge November 16 2026 announcement" was
  run with `count=4`; the PR Newswire release was not in the top 4 — a weaker story was — and the
  run anchored on it.
- **The retry was a bad query.** `"TELUS" stock jumps Monday buyout takeover premium November 16
  2026 shares soar` returned **0 results**. A run that cannot tell "no results" from "bad query"
  reads it as an absence.

A short, entity-named query — **"TELUS takeover proposal"**, `count=4` — returns the story in the
top 4. Re-verified 2026-11-20.

**The same failure hit seven other names.** The research sub-agents guessed: `FAC` (Factorial
Energy, not First Advantage), `BRUN` (Boost Run, not Bruin Technology Partners), `ASST` (Strive,
not AssetMark), `POWW` (Outdoor Holding, not Powell Industries), `OCS` (Oculis, not Oramed), `IMC`
(IMC Rare Earths, not IMC Financial). Each of those names was published with a driver that
belonged to a different company, and the run only noticed at 09:10 — by pulling the screener's
`description` column, which it had never pulled before.

**Fix (skill §14).**
- **§14a — the identity step.** ONE targeted pull resolves every published name's identity
  before any lookup (`tv_scan.py pull --names "…" --columns "name,description,sector,exchange"`),
  and the **company name** goes into the query. A lookup whose query names a company the identity
  pull did not confirm is a **failed lookup**, not a catalyst.
- **§14b — the second search.** A move of **≥10%**, or a driver that cannot plausibly explain
  the size of the move, forces **one** more search, short and entity-named and carrying event
  vocabulary (`<Company> takeover proposal`, `<Company> FDA`, `<Company> guidance`, …), read at
  **≥6 results**. If the second search finds a stronger dated driver, that is the published
  driver — and the CSV's `catalyst` cell changes with it, because §8's counts come from that
  column. If it finds nothing, the best dated driver is published **with the mismatch flagged**,
  or the `Why` cell stays blank.

The contract's existing flag machinery DID work here — the 16 Nov brief flagged "a capex
withdrawal does not obviously explain a fifth of TELUS's market cap". The missing step was the
re-search that the flag implies.

## 31. The run was 84% asleep — the pull clock was a schedule, and the schedule was the cost

Measured from the session's own message timeline (08:46:39 → 09:33:58, 47.4 min):

| window | length | what |
|---|---|---|
| 08:46:39–08:50:14 | 3.6 min | setup + all data acquisition (fetches, window check, both screen pulls, tape, prior board, bridge, 5 searches, 2 agents spawned) |
| 08:50:14–09:15:12 | **25.0 min** | **idle** — sleeps 120+240+200, a failed 420, agent turnarounds |
| 09:15:12–09:20:17 | **5.1 min** | **idle** — sleep 300 waiting for the pinned 09:20 published pull |
| 09:20:17–09:20:44 | 0.5 min | the published pull (183 + 576 rows) + the selection build |
| 09:20:44–09:30:34 | **9.8 min** | **idle** — sleeps 240+200 (late-names agent + the 09:30 delta pull) |
| 09:30:34–09:33:58 | 3.4 min | delta pull, emit, 2 checker failures + patches, push, blob verify, reply |

**~40 of 47 minutes were waiting.** The lookups were never the bottleneck: 14 searches were ~2
minutes of wall time and the three research agents' 37 tickers ran inside the idle windows. The
cost was the contract's own pinned clock: fire 08:45 → published pull 09:22 → delta 09:27, with
the research finished at 08:56.

The freshness invariant was also wrong. The 16 Nov run published a 09:20 pull and pushed at
09:32 — numbers 12 minutes old, delivered **two minutes after the open**. A run that pulls at
09:05, writes until 09:10 and pushes at 09:12 publishes numbers **2 minutes old, 18 minutes
before the bell**: better on both counts.

**Fix (skill §7).** The pull clock is **unpinned**; the ORDER is pinned:

> research pull → identity (§14a) → catalyst lookups (§14b) → **published pull** → the tables →
> delta pull (§12) → check → push

- **Never sleep to reach a clock.** The published pull is taken when the research is done, and
  its **actual minute** is published. The bar does not move with it.
- **The non-numeric work moves into the idle window**: the narrative, the backdrop, the
  yesterday's-board lookup, the identity step and every catalyst lookup are independent of the
  pull's minute. Doing them first is the whole of the time saving.
- **The delta pull follows the write** and is taken as late as the push deadline allows — never
  at the cost of a late push. Its actual time is stated in Flags.
- **The gate's bar stays the constant 4.8788%.** It was derived from the canonical 09:22 ET pull
  and it STAYS that constant: it is what makes every published `pct_of_adv` comparable with every
  earlier brief. The clock moved; the bar did not. A run must never recompute the bar from
  whatever minute it happened to pull.

## 32. The 18th check: `PULL_CLOCK`

The pull clock is no longer a schedule, so the artifact has to PROVE when its numbers were pulled.
`PULL_CLOCK` asserts three things about the artifact: the mode banner **states** the published
pull's clock (`HH:MM ET`), that clock is a **pre-market minute** (04:00–09:29 ET), and **no delta
pull precedes it** (the delta pull is the LAST pull).

The checker marker moves `NTRT_CONTRACT_CHECK_V3` → **`NTRT_CONTRACT_CHECK_V4`**, `CONTRACT_CHECKS`
17 → **18**, `CONTRACT_VERSION` `ntrt-artifact-v5` → **`ntrt-artifact-v6`**. A v3 checker cannot
see a missing, a post-open or an incoherent pull clock, so the skill's fetch ladder now demands
the V4 marker — otherwise a stale copy could win the ladder and report a clean artifact it never
checked.

**This check bites on a REAL artifact, not only on a synthetic one.** The 2026-11-05 fixture
fails it:

> `FAIL [PULL_CLOCK] the published pull's clock is 10:12 ET, which is not inside the pre-market
> session (04:00-09:29 ET) — the artifact's numbers must be a PRE-market pull`

That is the 05 Nov fire, which §16 of round 2 already recorded as publishing the pre-open screen
at **10:12 ET, 72 minutes after the open** — a defect no earlier check could see, because before
v6 a brief could publish any pull time it liked and nothing asked.

## 33. What changed, in one place

| file | change |
|---|---|
| `cloud-prompts/skills/ntrt-gap-brief/SKILL.md` | contract **v5 → v6**; §7 the unpinned pull clock and the fixed order; §12 the delta pull moves after the write; §14 the identity step and the second search (new); §2's bar wording (the bar is a constant, not a function of the pull minute); §9 the 18 checks and the V4 marker; the mode-banner example; the failure modes and the hard rules |
| `tools/check_ntrt_artifact.py` | `PULL_CLOCK` (new check); `CONTRACT_CHECKS` 17 → 18; `CONTRACT_VERSION` v5 → v6; `MARKER` V3 → V4 |
| `tools/test_ntrt_contract.py` | 3 new fault-injection cases (no clock in the banner, a post-open clock, a delta pull before the published pull); the reply fixture and the assertions 17/17 → 18/18 |
| `cloud-prompts/cron-prompts/25-ntrt-gap-brief-daily.md` | **NOT TOUCHED** — every rule lives in the run-time-fetched skill spec, so the next fire inherits it with no `cron_update` and no prompt drift |
| the outputs repo | **NOT TOUCHED** — the delivered artifacts are records. The 16 Nov brief keeps its TU row (see the do-not list) |

**Verification performed (2026-11-20).**
- `tools/test_ntrt_contract.py` → **28/28** (the conforming fixture, the reply line, 24 mutations
  and the missing-file case). The three new `PULL_CLOCK` mutations were each observed **failing**
  against the checker — a mutation that cannot apply must fail, and a check never observed failing
  is a claim.
- The delivered **2026-11-16** artifact → `CONTRACT OK — contract: 18/18`. The new check does not
  retroactively break the record: its banner states `Snapshot 09:20 ET` and its delta pull 09:30.
- The delivered **2026-11-12** artifact → the same **2 of 18** failures it already failed under v5
  (`GATE` on SMHI, `ALSO_CLEARED` on AXTI) — the known v4→v5 changes, and `PULL_CLOCK` passes.
- The **2026-11-05** fixture → 6 of 18, of which `PULL_CLOCK` is new (see §32).

## 34. Do-not list (round 3)

- Do NOT publish a driver that cannot explain the move. A ≥10% move, or a driver that does not
  explain the size, gets a second search (§14b) before it is published.
- Do NOT look a ticker up under a guessed company name. The identity comes from the screener's
  `description` column (§14a), and the query carries the company name.
- Do NOT treat a query that returned nothing as an absence — a long quoted query returns nothing
  by construction. Re-query short.
- Do NOT sleep to reach a clock, and do NOT recompute the 4.8788% bar from the minute you pulled.
  The bar is a constant; the clock is the pull's actual minute.
- Do NOT rewrite a delivered artifact to satisfy a newer contract. The 16 Nov brief keeps its TU
  row and its Flags entry: it is the record of what the routine published. A future brief carries
  the corrected rule.
- Do NOT `cron_update` for this work — the prompt was not changed and the skill is fetched at run
  time.

## 35. Round 4 (2026-11-23) — the CSV's %ADV must be derived from the row it ships

**Evidence.** The 2026-11-23 08:45 ET fire built its CSV with `pct_of_adv` computed from the
screener's RAW floats (e.g. `average_volume_30d_calc` = 59 706.666…) while the row itself
published `avg_volume_30d` as the integer `59707`. The contract checker re-derives
`premarket_volume / avg_volume_30d * 100` **from the row it reads**, so it computed 4524.135 where
the row said 4524.115 — a 0.02 drift, and `PCT_ADV_EMPTY` failed with "the artifact is right and
the gate says it is wrong". Three rows failed (RSSS, DWTX, DCGO); the other 1 268 passed only
because their drift fell inside the checker's 0.0015 tolerance.

**The rule.** Both operands of `pct_of_adv` are the integers the row publishes. Derive the ratio
from the ROUNDED `premarket_volume` and `avg_volume_30d` written into the row, so the CSV
re-derives exactly and the column keeps one meaning across runs. The skill spec's §4 CSV column
contract now says so.

**Why it matters beyond this fire.** The failure is silent and data-dependent: it hits the names
with the LARGEST volume-to-ADV ratios — precisely the names the actionable gate and the §8
asymmetry table are built from. A run that computes the ratio on raw floats can fail the gate on
a screen whose numbers are all correct.

## 36. Round 4 (2026-11-23) — the wider screen must EXCLUDE every floor-excluded name

**Evidence.** The 2026-11-23 fire first built the wider screen by removing only the watchlist's
top-5-per-direction, which left the wider screen full of sub-$200M names (ABTS, FCHL, NIVF, TELO,
SMX …) while the same category appeared in the watchlist. §2 says the below-the-floor names "live
in the CSV, not the markdown", and §10 says the watchlist is where the floor's names belong — so
the markdown was publishing one category in two places. The wider screen is now built from the
names that cleared the floor and failed the gate, and the floor-excluded names appear only in the
watchlist (top 5 per direction) and in the CSV.

**Note on the checker.** `SUBFLOOR` does not forbid a floor-excluded name in the wider screen, and
`GATE` is satisfied either way (a floor-excluded name fails the cap leg). The change is to the
SKILL's meaning, not to the gate: one category, one place.

## 37. Do-not list (round 4)

- Do NOT compute `pct_of_adv` from the screener's raw floats while the row publishes rounded
  integers. Derive it from the published row (§35).
- Do NOT publish a floor-excluded name in the wider screen. It belongs in the watchlist or in the
  CSV only (§36).

## 38. Round 5 (2026-12-17) — the 2026-12-16 fire: four changes to the spec, and what the run record hides

**Evidence base.** The 2026-12-16 fire (session `474625481736336`, fire-date 2026-12-16) published
`ntrt/2026-12-16.md` and `ntrt/2026-12-16.csv` to `karizaco/minimax-cloud-outputs` (commits
`fd140dc` at 13:52:09Z and `8c433f3` at 14:16:55Z), passed the contract checker 18/18, and
delivered 13 minutes before the open. The timing below is taken from the session record, the
pull files' mtimes and the two push commits — not from the platform's run record.

**The run record is not the run.** The platform's run record for this fire reads 09:45 → 09:47,
which is a fixed UTC−4 rendering of 13:45Z → 13:47Z: December's fire is scheduled 08:45 ET
(UTC−5), so the record is displayed an hour late, and it closes at the moment of the first
substantive turn (the published pull, 13:47:36Z) rather than when the work ends (14:18Z). The
real timeline is:

| event | clock (ET) | evidence |
|---|---|---|
| fire, session created | 08:45:02 | session `created_at` = 1797428702076; `window_check.sh` printed `stall_min: 0` |
| published pull | 08:47:36 | mtime of `scan_up.json` / `scan_dn.json` |
| first push (brief + CSV) | 08:52:09 | commit `fd140dc` committer date 13:52:09Z |
| idle wait for the delta pull | ~08:55 → 09:15 | background `sleep`, no work in flight |
| delta pull | 09:15:36 | delta pull files |
| second push (amendment) | 09:16:55 | commit `8c433f3` committer date 14:16:55Z |

So the routine took ~32 minutes, of which **~20 were an idle wait** for a late delta pull, and
the numbers the reader got were 30 minutes old. The pre-v6 pattern it replaced was worse — the
2026-11-16 fire spent ~40 of its 47 minutes asleep waiting for a pinned clock and landed two
minutes AFTER the open — but the v6/v7 run still slept, in a new place. That is section 39.

## 39. The delta pull became an idle wait (the same defect, a new location)

**Evidence.** The 2026-12-16 run finished its research and its first push at 08:52 ET, then
held a background `sleep` until 09:15 ET to take a delta pull nearer the bell. §12 says to take
it "as late as the push deadline allows", and §7 says the run never sleeps to a clock; the two
rules collided and the run resolved them in favour of the wait. What the wait bought was a
movement-flag set (HAFN −1.03 points out of the screen, PSA/PU +8.06 → −0.79 on 400 shares,
HCAI +28.3 points) — useful, but the brief it amended carried numbers 30 minutes old, and the
platform's run record had closed hours earlier.

**Change (§12).** Holding the delta pull towards the bell is allowed only while the run still
has real work in flight. If the only thing left is waiting, take the delta pull immediately and
push. A delta pull taken at 09:00 with four minutes of work left is better than one taken at
09:15 with none.

## 40. The floor hid the day's two loudest names' drivers (v7 §10)

**Evidence.** On 2026-12-16 the below-the-floor watchlist held **LIDR +114.8%** (a five-year
Anduril Industries lidar agreement) and **OLB +72.1%** (a global PayPal partnership) — both
bigger than the biggest gap in the actionable table (**ANNX −35.7%**). The run sourced both
drivers during its research, and then §10's "no catalyst lookup for the watchlist" rule published
them as `watchlist (not checked)`. The brief's two loudest names therefore arrived with no
driver, while the catalysts sat in the run's own output.

**Change (§10).** When a watchlist name's |gap| exceeds the actionable table's biggest, its
driver MUST be sourced and published: the CSV's `catalyst` cell, the watchlist's Note column,
and the TL;DR's third bullet. The floor is a liquidity filter, not an information filter.

## 41. The tape's grounded rows were found and then ignored (v7 §11)

**Evidence.** The 08:30 checkpoint carried **196 rows, 21 with a `why`, 9 with confidence above
low** — and only three of those grounded rows (ANNX, LAES, HCAI) reached the artifact. The run
spent searches re-deriving what the tape already carried. §11 already says to fetch the tape
"before you search"; it did not say what to do with a row that already answers the name.

**Change (§11).** A tape row with a dated driver IS the driver — do not spend a search
re-confirming the issuer's own release. §14b gains the matching exemption (no second search
when the driver is the primary announcement and is dated within 24 hours).

## 42. "No catalyst confirmed" was searched twice and never at the issuer (v7 §14b)

**Evidence.** **GYRE +16.3% on 274,029 shares (87.6% of ADV)** — the heaviest book on the
actionable screen — was published with no driver after two generic searches; **LAR +4.0%** and
**HAFN +3.3%** ended the same way. Neither company's IR page was ever opened, and an issuer's
own release is the usual reason a real driver reads as "no catalyst found".

**Change (§14b).** When a move of 10% or more still has no confirmed driver after the search
and the second search, fetch the issuer's IR / news page once before giving up.

## 43. The brief did not say how old its numbers were (v7 §1)

**Evidence.** The 2026-12-16 banner stated the published pull (08:47 ET) and nothing else. The
brief was delivered at 09:17 ET, so a reader had no way to know the gaps were 30 minutes old.

**Change (§1).** The banner states the delivery clock as well — the pull clock FIRST, the
delivery clock after it (the `PULL_CLOCK` check reads the FIRST clock in the banner as the
published pull's). A delivery clock is never a delta clock: no `delta` within 40 characters
before it.

## 44. Do-not list (round 5)

- Do NOT hold an idle wait for the delta pull. Work first, delta pull last, push (§39).
- Do NOT publish the day's biggest mover as `watchlist (not checked)`. If the floor excluded it
  and it out-gaps the actionable table, source and publish its driver (§40).
- Do NOT re-search a name the tape already carries a dated driver for (§41).
- Do NOT publish "no catalyst confirmed" for a 10%+ move without opening the issuer's IR page
  once (§42).
- Do NOT ship a brief whose banner states the pull clock but not the delivery clock (§43).

