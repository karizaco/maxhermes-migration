# IMPROVEMENTS — 2026-12-24: cron #08 — the Nasdaq tape origin is UNREACHABLE from the Cloud egress

**Date:** 2026-12-24 (Thursday)  
**Scope:** cron #08 `stock-screener-pre-market-gapper`, the 08:34 ET fire  
**Fire:** 2026-12-24 08:34 ET (`window_check.sh` → `fire-date: 2026-12-24 · replay: no`, `stall_min: 0`)  
**Artifact:** `daily-screens/2026-12-24/pre-market-gapper.md` + `.csv` + `_premarket-pull.json`, contract `premarket-artifact-v7`, **46/46 checker checks passed**, flagged 0 / scanned 12, `degraded_sources: 3`.

> **CORRECTION (2026-12-24, cron #20, later the same day).** The Nasdaq origin is **NOT**
> blocked from this egress. The "unreachable" verdict is a CLIENT defect: `curl` exits 92 under
> HTTP/2 and 28 under HTTP/1.1, and the `Chrome/120.0.0.0` User-Agent is silently blocked even
> over `urllib` (every request hangs to its timeout, 0 bytes). Over `urllib` with a **plain
> `Mozilla/5.0` UA**, `/api/quote/{SYM}/info` returns HTTP 200 in 0.1-0.6 s (38/38 sampled
> symbols on cron #20's 16:00 ET fire, 4,802/4,857 settled prints over the full universe).
> **Re-probe with a plain UA over `urllib` before publishing an outage claim about this host.**
> The rules below still stand as the fallback for a genuinely silent tape. Evidence:
> `docs/IMPROVEMENTS-cron20-eod-watchlist.md` (2026-12-24 section) and the shared contract
> `cloud-prompts/_shared/PROMPT-BLOCKS.md` (source ladder, rung 4), both corrected in the same
> day.

## What died

The routine's source of record is `api.nasdaq.com`'s `extended-trading` tape plus `/info`. From this egress **the Nasdaq origin is unreachable**: the TLS/HTTP2 handshake completes and the response never arrives (`curl` exit 92 under HTTP/2, exit 28 under HTTP/1.1), on `api.nasdaq.com` — the same symptom already recorded for the Nasdaq rung in `_shared/PROMPT-BLOCKS.md` (unreachable since 2026-12-18).

Measured on this fire:

| Source | Endpoint | Result |
|---|---|---|
| Nasdaq tape | `api.nasdaq.com/api/quote/<SYM>/extended-trading` | `curl` exit 92, no response |
| Nasdaq `/info` | `api.nasdaq.com/api/quote/<SYM>/info` | same origin, same result |
| Cboe delayed quotes | `cdn.cboe.com/api/global/delayed_quotes/quotes/<SYM>.json` | **HTTP 403** (Cloudflare WAF), with and without a browser User-Agent |
| Yahoo chart API | `query1.finance.yahoo.com/v8/finance/chart/<SYM>?interval=1m&includePrePost=true` | HTTP 200, but the intraday chart **still ends 2026-12-23 19:59 ET** — it carries no 2026-12-24 pre-market bars |
| TradingView america scanner | `scanner.tradingview.com/america/scan` | **ok** — the live pre-market aggregate |

**The consequence is a board with no tape.** The published engine priced **0 of 12** Focus names and produced an artifact with an empty Focus scan — not because the names did not trade, but because both price sources were blocked. The gate has three legs (`|gap| >= 4.0` AND `pm_volume >= 50,000` AND `exec_shares >= 25`); with the tape gone the **size leg is unrecoverable by construction**, so no name can be FLAGGED even though five names printed at or beyond the bar (USAR −8.53%, UUUU −5.34%, ASST +5.12%, MP −4.94%, MSTR +4.62%).

## What was published, and how

The run used a **documented substitution**: the published engine (`premarket_pull.py`, marker `premarket-pull-v3`) was run with ONE change — the tape leg served from TradingView's live pre-market aggregate instead of Nasdaq — and the renderer (marker `premarket-render-v3`) was given a degraded-tape mode so that every published sentence about the source of record, the size leg and the freshness field is TRUE of this fire.

- `exec_shares` is published as **0 = unevidenced (NOT "no trade")** on every row, with `flag_reason` and the `## Flags` block saying so; the verdict vocabulary is unchanged, so the five bar-clearing names read `BORDERLINE_THIN` — the size gate could not be evidenced, so they are not flags.
- `pm_volume` is TradingView's pre-market volume, which **undercounts the consolidated tape** (a documented defect of that field) — published with that source named.
- `tape_lag_min` on this fire is the age of the **READING** (a live pull), not of a print: TradingView publishes no internal timestamp for its pre-market aggregate, so the staleness of the underlying prints is **not observable**.
- The market ladder (TradingView, `type=stock`, market cap > $200M, pre-market volume > 20,000, `|gap| >= 4%`) was unaffected and remains the artifact's primary table.

**The deviations from the published engines were local to this run** (a wrapper around the pull, and a small `tape_down` mode in the renderer). They are described here because the next fire will download the UNPATCHED engines and hit exactly the same wall.

## The recommendation (a deliberate decision, not a cron firing)

This skill spec is shared by cron #04, #07, #08, #09 and #10, so the procedure change needs a deliberate decision. The three pieces that would make the next #08 fire survive this outage:

1. **Make the substitute path native to `premarket_pull.py`** — when the tape leg returns nothing, fall through to TradingView's pre-market aggregate, publish `exec_shares = 0` with `size_unevidenced`, and let the verdict machinery do the rest (the wrapper used on this fire is a working reference implementation).
2. **Make the renderer's source-health table DERIVED, not hardcoded** — the rows for the Nasdaq tape, `/info` and Cboe are literal `"ok"` strings today, so a degraded fire would publish a table claiming three sources that never answered. A `source_status` map in the pull JSON (status + role per source) removes that class of false claim.
3. **Teach the Yahoo rung its own failure mode** — Yahoo's chart answering 200 while carrying no bars for the current session is a *content* failure, not a fetch failure, and the source ladder's "check the body" rule does not cover it.

## Also worth knowing

- **Today was a HALF SESSION** (regular close 13:00 ET). Every "after today's close" reference in a forward calendar must say 13:00 ET on 2026-12-24.
- The **US–China trade-truce extension** (six months) unwound the critical-minerals complex: USAR −8.53%, UUUU −5.34%, MP −4.94%, CRML, AAMY/UAMY, ALOY. One story, one group — the kind of move a per-name screen reads as six unrelated gaps.
- The **crypto-treasury complex** moved with bitcoin (+3.11% overnight from the 2026-12-23 16:00 ET close, per CoinGecko): MSTR +4.62%, ASST +5.12%, HOOD +4.70%. The engine's `CRYPTO_BASKET` lists the miners but **not MSTR or ASST**, so a bitcoin-treasury name is classified `IDIOSYNCRATIC` unless the basket is extended.
