# IMPROVEMENTS-cron22 — the weekly brief's index history path, and a settled-close correction

- **Date:** 2026-11-29 (Sunday)
- **Routine:** cron #22, `weekly-market-recap-preview` (Sunday 17:47 ET)
- **Fire:** 2026-11-29 → artifact `weekly/2026-11-29-preview.md` in `karizaco/minimax-cloud-outputs`
- **Scope:** cron #22's data path — the index/cross-asset history source, the settled-close rule for `get_quotes`, and the earnings-date tiebreak

## Why this document exists

The 2026-11-29 fire ran with **Yahoo unavailable** (HTTP 429 on every request from this egress,
including the cookie+crumb handshake) **and CBOE's index-history CSVs returning HTTP 403**. The
routine still produced a full weekly brief with every published weekly figure matching the
press exactly — because a path existed that no fleet prompt documents.

This document records that path, and one correction to an existing rule that would have made a
future run publish a wrong daily change.

---

## 1. `market-recap price_history` — the weekly/index history path

The `market-recap` pack on the MCP-over-HTTP bridge exposes **four** tools. `PROMPT-BLOCKS.md`
documents three (`get_quotes`, `top_movers`, `market_snapshot`). The fourth, **`price_history`**,
appears in `--list-packs` output but is documented nowhere:

```bash
printf '%s' '{"symbols":["^GSPC","^IXIC","^DJI","^RUT","^VIX"],"start_date":"2026-11-16","end_date":"2026-11-28"}' > ph.json
python3 /workspace/mcp_bridge.py market-recap price_history ph.json
```

### The argument shape

- `symbols` — **a LIST**, and `start_date` is **REQUIRED** (`YYYY-MM-DD`). `end_date` is optional.
- A comma-joined STRING for `symbols` is rejected.
- Omitting `start_date` returns `invalid_arguments … start_date is required`, and **that error
  body carries an `examples` field with the valid call shapes.** Read it; do not guess.

### What it returns

Per symbol, a `days[]` array of `{date, open, high, low, close, volume, previous_close,
daily_return_pct}`. Because it carries each session's **own** `previous_close` AND the day's
`daily_return_pct`, the entire weekly path — Friday-to-Friday %, the per-session path, and the
prior-Friday anchor — comes from **one call with no separate anchor pull**.

### Why it matters: it is the ONLY cheap index-history path

Measured 2026-11-29, one call, 17 symbols, 17/17 served, ~30 KB:

| Series | Covered by `price_history`? | Covered by `get_quotes`? | In shibui `stock_quotes`? |
|---|---|---|---|
| `^GSPC ^IXIC ^DJI ^RUT ^VIX` | **yes** | yes | **no** |
| `^TNX ^FVX ^TYX ^IRX` (yields) | **yes** | yes | no |
| `CL=F BZ=F GC=F SI=F` | **yes** | yes | no |
| `DX-Y.NYB EURUSD=X JPY=X BTC-USD` | **yes** | yes | no |

shibui's `stock_quotes` returned **no** `^GSPC` / `^IXIC` / `^RUT` rows — the only `^COMP`-shaped
row it returned was a coincidental ticker, not the Nasdaq Composite. So without `price_history`
there is **no** index-history path at all when Yahoo is 429.

### The holiday-bar trap (the one thing to read carefully)

`price_history` **emits a bar on MARKET HOLIDAYS for some series.** The `^VIX` series carried a
**2026-11-26 bar (close 26.80) on Thanksgiving** — a session that did not exist.

Consequence: the Friday VIX change taken from `previous_close` reads **−11.16%**, when the true
change from the last REAL session (Nov 25 close 28.29) is **−15.83%**.

- A **Friday-to-Friday weekly %** is unaffected — it uses the two Friday closes (35.89 → 23.81).
- A **day-over-day % read from `previous_close`** can be wrong on a holiday-shortened week.

**Rule: compute the day change from two adjacent REAL session bars, and sanity-check that a
holiday gap carries no bar.** The 2026-11-29 artifact published the Friday figure with this
caveat stated rather than silently picking one.

## 2. CORRECTION — `market-recap get_quotes` DOES serve a settled close

`mcp-bridge-and-blocked-sources` currently says:

> "for a SETTLED close use the Yahoo chart API, not the bridge"

**That is too strong for a CLOSED session.** Measured on 2026-11-29 (a Sunday fire, i.e. well
after the Friday close):

- `get_quotes` returned `price`, `previous_close`, `change_pct`, `volume`, `day_high`, `day_low`,
  `as_of: "2026-11-27T18:00:00.000Z"` and **`market_state: "closed"`** for **44/44 symbols**
  (20 ETFs + 24 single names, two batched calls).
- Every Friday close was cross-checked against the shibui history table with **ZERO mismatches
  above 0.05%** (largest single discrepancy: ARM at 0.0117%).

The pre-bell instability that the existing note describes is an **INTRADAY** defect (a 15:58 ET
tick served at 16:00 ET), **not** a settled-close defect. The rule should read:

> For a settled close, read `market_state` and `as_of` first. After the close, the bridge serves
> the settled close and it agrees with an independent source; the defect is intraday only.

This matters because it removes a false "the bridge is unusable for closes" conclusion that would
push a routine into Yahoo — which on 2026-11-29 was 429 on everything.

## 3. The pairing that worked with Yahoo fully unavailable

| Layer | Source | Role |
|---|---|---|
| 1 | bridge `price_history` | index + cross-asset levels and weekly % |
| 2 | bridge `get_quotes` | constituent closes (44/44, `market_state: closed`) |
| 3 | shibui `stock_data_query` | **independent** check on every close |
| 4 | TradingView `change\|1W` | **independent** check on every weekly % |

The TV `change|1W` column matched the computed weekly % for **21/21 ETFs with a maximum absolute
difference of 0.000 percentage points**. This is a genuine cross-source confirmation: TV and the
bridge are different vendors behind different code paths, so agreement is evidence, not a
tautology.

**Every published weekly figure matched the press exactly** (AP / Dow Jones Data Talk):
S&P **+387.10 pts / +5.60%**, Dow **+2,627.61 / +5.5%**, Nasdaq **+1,511.77 / +6.7%**,
Russell **+168.51 / +6.5%**.

## 4. CBOE's index settle CSVs are currently unreachable

Both shapes of the CBOE history path returned **HTTP 403 `AccessDenied`** (S3) from this egress
on 2026-11-29, for all six index symbols tested:

- `cdn.cboe.com/data/us/indices/daily_prices/{SYM}_History.csv`
- `cdn.cboe.com/api/global/delayed_quotes/historical/{SYM}_History.csv`

The venue's authoritative settle series is therefore **not** currently readable, and the bridge
is the substitute. This is recorded as a **degradation in the artifact's Source health**, not
silently absorbed. It is worth re-probing on a later fire — a 403 from a CDN is not necessarily
permanent, but it should not be assumed permanent either.

## 5. The earnings-date tiebreak: the issuer beats the calendar

Several published earnings calendars (EarningsMadness, MarketChameleon, CapitalMEG) still listed
**CrowdStrike (CRWD) for Dec 1 AMC**. CrowdStrike's own **8-K (SEC EDGAR, filed Nov 23)** shows
it **reported on Nov 23** and **cancelled** the Dec 1 call, replacing it with an 8:00 ET call
that same morning. The TradingView scanner's `earnings_release_date` agreed with the filing.

**Rule: when a published earnings calendar and the issuer's own 8-K / IR page disagree, the
issuer wins.** Stale calendar entries are common, and for a universe member they are the
difference between "has an event next week" and "does not" — which changes the artifact's
action-items section.

The 2026-11-29 artifact therefore publishes **no universe name as reporting in the Nov 30 – Dec 4
window** (nearest: COST Dec 10, ORCL Dec 14, MU Dec 17), and CRWD's −5.33% week is correctly
read as **post-earnings drift**, not pre-earnings positioning.

## 6. Also recorded: the TradingView sector-index filter is still broken

`type=sector` on `/america/scan` returned **`totalCount: 0`** — the **same defect as the
2026-11-22 fire**. Cron #22's sector section therefore rests on the SPDR ETF proxy set with **no
independent sector-index corroboration**, and says so in Source health. Two consecutive fires
with the same zero-row result makes this a standing gap rather than a one-off.

---

## Recommended follow-ups

1. **Document `price_history` in `cloud-prompts/_shared/PROMPT-BLOCKS.md`** under the source
   ladder, with its argument shape and the holiday-bar trap. It is the only index-history path
   and no prompt mentions it.
2. **Amend the settled-close rule** in the bridge topic per §2 above.
3. **Re-probe CBOE's `daily_prices` CSVs** on a later fire and record whether the 403 persists.
4. **Add `type=sector` to the fleet's scanner-defect watch list** — two consecutive zero-row
   results.
