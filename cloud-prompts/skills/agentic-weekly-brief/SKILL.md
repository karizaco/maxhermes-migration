---
name: Agentic weekly brief
description: >-
  Generate the weekly recap and forward-looking preview: week's tape across
  indices and sectors, watchlist weekly performance, next week's macro + earnings
  + Fed speakers, themes for the week ahead. Uses MCPs (no per-call cost),
  writes to the local research vault. Runs on cron Sunday 17:47 ET.
---

## Scheduled-run conversation title (FIRST ACTION)

If this session was started by a scheduled cron run — the first message begins with
`# Cloud Mavis cron:` — set this conversation's title before doing anything else. Every scheduled
run gets its own conversation; it is never appended to an earlier run's conversation.

1. Resolve today's date in US/Eastern: `TZ=America/New_York date +%d-%m` (day-month, no year).
2. Build the title: `[<DD-MM>] <NN>-<routine name>`. Take `<NN>` and `<routine name>` from the
   first line of that cron prompt (`# Cloud Mavis cron: <routine name> (cron #NN)`).
   Example: `[31-10] 12-cross-asset-correlation-snapshot`.
3. Set it with one call: `mcp_invoke` with tool_name `session_update` and arguments
   `{"session_id": "me", "title": "<the title>"}`. `me` means THIS conversation.
   If `mcp_invoke` reports that the tool is unknown, call `tool_search` with the query
   "session title update", then retry the same `mcp_invoke` call.
4. If the title cannot be set for any reason, carry on with the routine. This step must never
   block, delay, or fail the artifact.

If this session was NOT started by a scheduled cron run, ignore this section.

# Agentic weekly brief

Generates a weekly recap + forward-looking preview. Companion to the pre/post-market briefs. The "Sunday evening sit-down" brief.

## When

- Cron: `47 17 * * 0` America/New_York (Sunday 17:47 ET)
- Manual: user asks "give me the weekly brief" or "what's the week ahead"

## Output

- `C:\Users\admin\.minimax\projects\coding-shared\research\briefs\YYYY-Wnn-weekly.md` (ISO week format, e.g. `2026-W38-weekly.md`)
- Companion 1-page TL;DR at `research/briefs/YYYY-Wnn-weekly-tldr.md` (≤ 80 lines, phone-readable)
- Compact ≤60-line summary in the reply / cron report.

## Steps

### Recap section

1. **Index week-over-week — from prior Friday close to this Friday close, explicitly.**
   Compute the two Friday closes yourself and divide. Never take a vendor's "5-day change"
   without checking which anchor it used.

   - **Levels (source of record):** MCP bridge `market-recap price_history`, ONE call with all
     five symbols and explicit dates, so the bar set is unambiguous:
     `{"symbols": ["^GSPC","^IXIC","^DJI","^RUT","^VIX"], "start_date": "<prior Fri>", "end_date": "<this Fri>"}`
     That returns `days[]` with `close`, `previous_close` and `daily_return_pct` per session.
     Check `paging.truncated` is `false` and `served == requested`.
   - **Independent corroboration (REQUIRED, and it is free):** FRED via the bridge's `fred` pack —
     `python3 mcp_bridge.py fred fred_get_series args.json` with
     `{"series_id": "<ID>", "start_date": "<prior Fri>", "end_date": "<this Fri>"}`.
     **No API key is needed** for `fred_get_series`. Series that carry the index levels:
     `SP500` (S&P 500), `DJIA`, `NASDAQCOM`, `VIXCLS` (VIX), `NASDAQ100`.
     Fallback if the bridge pack is unavailable — the keyless CSV, which needs no bridge at all:
     `curl -s "https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500&cosd=<prior Fri>&coed=<this Fri>"`
   - **Russell 2000 (`^RUT`):** FRED does **not** carry the Russell 2000 price level —
     `RU2000PR`/`RUTSP` do not exist at the source, and `fred_search "Russell 2000"` returns only
     `RVXCLS`, the Russell 2000 **volatility** index. So `^RUT` stays bridge-sourced, and
     **`RVXCLS` is published as its directional cross-check** (a vol index cannot confirm a level,
     so label it as direction only, never as a level match).
   - **The holiday-bar trap.** `price_history` **emits a bar on MARKET HOLIDAYS for some series.**
     Measured 2026-11-29: `^VIX` carried a **2026-11-26 bar (close 26.80) on Thanksgiving** — a
     session that did not exist — and the 2026 year-scan shows `^VIX` carrying **241 bars against
     238 for the equity indices**, i.e. three phantom sessions (Thanksgiving, Christmas and one
     more). Consequences: a **Friday-to-Friday weekly % is unaffected** (it uses the two Friday
     closes), but a **day-over-day % read from `previous_close` can be wrong**, and the **session
     count** in a week must come from the real calendar, not from the bar count. So: compute the
     weekly % from the two Friday closes, count the week's sessions against the **exchange
     calendar**, and when a series shows a bar on a date the calendar calls a holiday, drop it
     before computing any daily change for it. (Evidence:
     `docs/IMPROVEMENTS-cron22-weekly-brief-index-history-path.md`.)

   - **Yields:** `DGS10`/`DGS2`/`DGS30` on FRED lag a session against the Treasury's own
     par-curve CSV, so for the Friday curve use the **US Treasury daily yield-curve CSV**
     (`home.treasury.gov/.../daily-treasury-rates.csv/2026/all?..._format=csv`) as the primary
     and FRED `DGS*` as the corroboration.

2. **Sector weekly performance — from CONSTITUENTS, not from a sector filter.**

   > **Do not retry a `type=sector` scanner filter.** Measured 2026-12-13: the
   > `/america/scan` market contains **no `sector` type at all** — the only types that exist are
   > `stock`, `fund` and `dr`. Every filter shape tried (`type=sector`, `type=match`,
   > `sector not_empty`) returns `totalCount: 0`, and it has done so on four consecutive fires.
   > It is not a request-shape bug; the endpoint does not serve sector indices. Stop retrying it.
   > The scanner also serves no index symbols (`^GSPC`, `SP:SPX`, `SP:SPX500-45` and the
   > `S5*` sector tickers all come back missing), so the INDEX leg can never come from here.

   **FETCH THE VALIDATED SCANNER CLIENT FIRST — a helper that is only called is not on disk.**
   `_shared/tv_scan.py` (capability marker `TV_SCAN_V2`) refuses a bad request shape before it
   is sent and, in `pull --body` mode, asserts that the pages are disjoint and that their union
   equals `totalCount` (exit 4 on either defect). Fetch it in STEP 1 with the ladder below — the
   contents API FIRST, because it is not CDN-cached. If the fetch fails, fall back to the
   hand-built body and apply the same assertions yourself.

   ```bash
   D=/workspace/tv_scan.py
   for U in \\
     "https://api.github.com/repos/karizaco/maxhermes-migration/contents/cloud-prompts/_shared/tv_scan.py?ref=main" \\
     "https://raw.githubusercontent.com/karizaco/maxhermes-migration/main/cloud-prompts/_shared/tv_scan.py" \\
     "https://cdn.jsdelivr.net/gh/karizaco/maxhermes-migration@main/cloud-prompts/_shared/tv_scan.py" ; do
     curl -sL --max-time 30 -H "Accept: application/vnd.github.raw" \\
       -H "Authorization: Bearer ${GITHUB_TOKEN}" -o "$D.tmp" "$U" 2>/dev/null
     if [ -s "$D.tmp" ] && ! head -c 200 "$D.tmp" | grep -q '"message"' \\
        && grep -q 'TV_SCAN_V2' "$D.tmp" 2>/dev/null; then
       mv -f "$D.tmp" "$D"; break
     fi
     rm -f "$D.tmp"
   done
   [ -s "$D" ] || echo "tv_scan.py fetch FAILED - use the hand-built body and assert coverage yourself"
   ```

   Build the sector table from the scanner's `sector` **column on stocks**, in ONE pull:

   ```bash
   cat > sect.json <<'EOF'
   {"filter":[{"left":"type","operation":"equal","right":"stock"},
              {"left":"market_cap_basic","operation":"in_range","right":[2000000000,9000000000000]}],
    "options":{"lang":"en"},"markets":["america"],"range":[0,4000],
    "columns":["name","change|1W","market_cap_basic","sector","exchange"]}
   EOF
   python3 tv_scan.py pull --body sect.json --out sect_rows.json
   ```

   Assert the pull is complete before using it: `rows == totalCount` and the union of the pages
   equals `totalCount` (`tv_scan.py pull --body` enforces this and exits 4 on a defect).

   Then, for each row: keep `exchange` in (NASDAQ, NYSE, AMEX), drop OTC, and compute a
   **cap-weighted** weekly return per industry:
   `sum(change_1W × market_cap) / sum(market_cap)`. Use `market_cap_basic` from the SAME row as
   the `change|1W` — never a cap fetched in a different call, so the weight and the return always
   describe the same company.

   > **THE ANCHOR RULE — this is a trap that silently publishes wrong numbers.**
   > The scanner's `change|1W` column is anchored to the scanner's **reference close**, which is
   > the **most recent** close — it is NOT a fixed calendar week. Measured 2026-12-14 (Monday,
   > market open): the same query that returns Dec 4 → Dec 11 on a Sunday returns **"Dec 11 → live"**
   > on a weekday, and NVDA's "weekly" figure reads **+0.48%** against a true Dec 4 → Dec 11 week of
   > **−8.13%**. This routine fires **Sunday 17:47 ET with the market closed**, so the anchor is
   > correct — but only then. Two consequences:
   >   1. **Never reuse a weekday scanner pull for a weekly figure**, and never carry a `1W` pull
   >      across a session boundary. Pull it fresh, with the market closed.
   >   2. **Reconcile the aggregate before publishing it** (below). The reconciliation is what
   >      catches a mis-anchored pull; without it, a wrong table passes every internal check.

   **Reconciliation — a DEFECT DETECTOR, not an equality test.** TradingView's industry taxonomy
   is **not** GICS: a TV industry is usually a *subset* of a GICS sector, and some large names land
   in a different TV industry than their GICS sector would imply (META and GOOGL are TV
   "Technology Services", not "Communications"). So the constituent aggregate is **not** a drop-in
   replacement for the ETF sector table, and a per-sector equality test would fail for reasons that
   have nothing to do with data quality. Measured 2026-12-13 with the CORRECT (market-closed) pull,
   the per-sector deltas against their ETF proxies ranged from **-0.03pp** (Health Technology vs
   XLV) to **-7.29pp** (Consumer Durables vs XLY) — eight of twenty industries exceeded 1.0pp for
   taxonomy reasons alone.

   Map each TV industry to its GICS-sector proxy and compare:

   | TV industry | GICS proxy | | TV industry | GICS proxy |
   |---|---|---|---|---|
   | Energy Minerals | XLE | | Health Technology | XLV |
   | Process Industries | XLB | | Health Services | XLV |
   | Non-Energy Minerals | XLB | | Consumer Non-Durables | XLP |
   | Electronic Technology | XLK | | Finance | XLF |
   | Technology Services | XLK | | Utilities | XLU |
   | Producer Manufacturing | XLI | | Industrial Services | XLI |
   | Commercial Services | XLI | | Transportation | XLI |
   | Distribution Services | XLI | | Retail Trade | XLY |
   | Consumer Durables | XLY | | Consumer Services | XLY |
   | Communications | XLC | | Miscellaneous | (none) |

   **THE GATE — apply it to the DRILL-DOWN, and fail closed:**

   - Compute the **median absolute delta** between the constituent aggregate and its ETF proxy
     across every mapped industry with **>=20 names**.
   - **If the median |delta| is > 1.0pp, the pull is DEFECTIVE — do not publish the drill-down.**
     Name it in Source health as a suspect pull. This is what catches a mis-anchored change|1W:
     measured 2026-12-14, the CORRECT (market-closed) pull gives a median |delta| of **0.89pp**
     with **3 of 20** industries up, while the MIS-ANCHORED (market-open) pull gives **4.10pp** with
     **16 of 20** industries up — the same ETF table, a wildly different picture.
   - Also check sign coherence: the count of industries with a positive weekly move must not
     contradict the ETF table. In the measured week the ETF table had **one** sector up
     (XLC +2.73%) and the constituent pull had **three** industries up; in the mis-anchored pull it
     had **sixteen**, against an ETF table that still showed only one up. A rising count of "up"
     industries against a falling ETF table is the signature of a bad pull, not a rotation.
   - If the gate passes, **publish both, with the divergence explained** — the divergences ARE the
     story. Measured 2026-12-13: **Consumer Durables -11.19%** against XLY's -3.90% says XLY's fall
     was concentrated in one mega-cap (TSLA, -14.97%, ~$1.44tn) inside a 42-name industry;
     **Communications +5.96%** against XLC's +2.73% says the sector's gain was narrow (APP alone was
     +15.75%), because META and GOOGL sit in a different TV industry. **Never publish the two
     numbers side by side without saying which one explains which.**
   - Industries with no proxy (Miscellaneous) are excluded from the table, not published raw.

   **What the sector table actually is.** The **SPDR ETF set is the sector table** — it is what a
   reader means by "sector performance", and it is what prior fires published. The constituent
   aggregate is a **drill-down that explains the move** ("what drove the sector table"), published
   beneath it, never in place of it. Do not publish the constituent aggregate as if it were the
   sector table, and do not replace the ETF set with a TV-industry taxonomy: the two have different
   membership and different weights.

3. **Watchlist weekly performance — the watchlist is a PUBLISHED FILE.**

   The watchlist is published on the outputs repo and is fetched at run time, exactly as cron #26
   (`agentic-pre-market-brief`) and cron #23 do:

   ```
   https://raw.githubusercontent.com/karizaco/minimax-cloud-outputs/main/refs/watchlist.yaml
   ```

   - **If it exists (HTTP 200):** publish a `## Watchlist` section from it — the tickers, their
     week % on the same Friday-to-Friday basis as everything else, and the top-3 winners and
     bottom-3 losers. Carry each ticker's `note` and honour `earnings_flag: true` by naming that
     name in the forward-preview earnings/action section. Quote the file path as the source.
   - **If it does not exist (HTTP 404):** **omit the section entirely** and say so ONCE in
     `## Source health` (one line: which URL was tried and that it is absent). Do **not** ship an
     empty "Watchlist" section and do **not** create a default watchlist with invented tickers.
   - **Then also publish the routine's deployed universe** as its own, separately labelled section
     (`## Deployed universe`) — the universe is NOT the watchlist, and the two must never be
     presented as the same thing.
   - The publish path, schema and an example live at `research/watchlist.README.md` and
     `research/watchlist.example.yaml` in `karizaco/maxhermes-migration`.
   - **Never** read `research/watchlist.yaml` — that path is the local Windows Mavis host and has
     not existed in the Cloud runtime since 2026-11-06. A 2026-12-13 fire published "watchlist.yaml
     does not exist" while the published file was sitting at `refs/watchlist.yaml`; that was a
     routine bug, not a missing source.

4. **Themes of the week.** `web_search` `<ISOWEEK> week recap <year>` from 2-3 sources (Reuters / WSJ / Bloomberg headlines). Synthesize 3-5 dominant themes.
5. **Macro events recap.** This week's FOMC / CPI / PPI / NFP / Treasury auctions (whatever actually happened). `web_search` confirmation.

   - **CPI, PPI and the unemployment rate have PRIMARY-SOURCE SERIES that need no key and no page
     scrape** — the BLS public API v2:
     ```bash
     curl -s -X POST -H "Content-Type: application/json" \\
       -d '{"seriesid":["CUUR0000SA0","CUSR0000SA0L1E","WPSFD4","LNS14000000"],"startyear":"2026","endyear":"2026"}' \\
       https://api.bls.gov/publicAPI/v2/timeseries/data/
     ```
     Series: `CUUR0000SA0` headline CPI index (NSA), `CUSR0000SA0L1E` core CPI index (SA),
     `WPSFD4` PPI final demand, `LNS14000000` unemployment rate. Measured 2026-12-13: this
     returned the November CPI index **336.040** and core **340.732** directly from BLS. Publish
     the **index levels and the m/m change computed from them**, not only the rounded y/y prose.

### Forward preview section

6. **Next week's macro calendar.** `web_search` `economic calendar next week <day-after>` — list major releases with date/time.
7. **Next week's earnings calendar.** TradingView MCP earnings filter or `web_search` `<next-week-iso> earnings calendar` — list all watchlist tickers + 3-5 biggest market-cap names not on watchlist.
8. **Fed speakers.** `web_search` `Fed speakers next week <day-after>` — list speakers + topics.
9. **Forward themes.** `web_search` `next week outlook <day-after>` — synthesize 2-3 themes traders are positioning for. Cross-check against prior week's themes.
10. **Watchlist action items.** Highlight any earnings dates, ex-div dates, or known events for the watchlist tickers in the next 5 trading days. Pull ex-dividend dates from the Nasdaq dividend API (`api.nasdaq.com/api/quote/{SYM}/dividends?assetclass=stocks`, browser UA) and **parse the dates as MM/DD/YYYY** — a date filter written for YYYY-MM-DD silently matches nothing.

### Composition

11. **Write full weekly brief** following template (scan line → TL;DR → Recap → Indexes → Sectors → Watchlist → Deployed universe → Themes → Macro events → Forward preview → Earnings → Fed speakers → Themes → Watchlist action items → Open research queue → Source health). The scan line is the bold line defined in `cloud-prompts/_shared/PROMPT-BLOCKS.md` `## DELIVERY`. It is also the first line of the chat reply. It does not replace the TL;DR, and `none` does not block the file.
12. **Write 1-page TL;DR companion** at `*-tldr.md` (Top 5 bullets only, ≤ 80 lines).
13. **Append audit line** to `research/logs/audit.log` with timestamp, action=`brief_rendered`, target=`weekly:<isoweek>`.

## Known source realities (do not re-discover these)

- **FRED needs no key** for `fred_get_series` on the bridge's `fred` pack, nor for the
  `fredgraph.csv` endpoint. It is the cheapest independent index-history source available and it
  covers SP500, DJIA, NASDAQCOM, VIXCLS and NASDAQ100. It does **not** cover the Russell 2000
  price level.
- **The CBOE index-history CSVs are blocked** (HTTP 403 `AccessDenied` on `cdn.cboe.com` for every
  path shape, with redirects followed). FRED's `VIXCLS` replaces them.
- **The TradingView scanner serves no sector indices and no index symbols** — only `stock`,
  `fund` and `dr`. Sector analysis comes from the `sector` column on stocks (§2); index levels
  come from the bridge and are corroborated by FRED (§1).
- **Yahoo's spot-FX daily bars carry a backshifted `close` field.** Measured 2026-12-13: on 3 of 4
  tested days the daily close matched the **prior** session's 21–23 UTC mark, and on Dec 11 EUR/USD's
  daily close (1.07619) printed **below that bar's own low** (1.07648). So for EUR/USD and USD/JPY
  use the **60-minute bar's 21–23 UTC (NY close) mark**, not the daily close. The DX-Y.NYB dollar
  index is unaffected — its daily close matches its own NY close. The ECB reference rate fixes at
  14:15 CET and can **disagree in sign** with the NY close on a volatile day; publish both stamps
  rather than choosing one.
- **A vendor's "5-day change" is not a weekly change.** Several weekly recaps quote a 5-day figure
  struck from the prior Friday's **open**; that is a different number from a Friday-close-to-
  Friday-close move and it is off by a few tenths of a point. Compute the weekly % from two Friday
  closes and say which basis you used.

## Hard rules

- Never place trades. Read-only by design.
- Use only MCPs and `web_search`/`web_fetch`. No browser automation.
- Recap data must be cited (MCP source + date).
- If week is short (holiday), note "shortened week, X trading sessions" at the top.
- Always cite sources (URL or file path) for factual claims.
- **Compute the weekly % from two explicit Friday closes.** Never publish a vendor's "5-day" or
  "1W" figure without checking its anchor, and never publish a scanner `1W` column pulled while the
  market was open.
- **One number per field, one source per field.** When two sources disagree, publish ONE and name
  the other in the cross-source conflicts note; never publish both as if they were equal.
- **Reconcile before publishing.** The sector table (§2) and the index table (§1) each have a
  reconciliation against an independent source. If the reconciliation fails, do not publish the
  table — say why.

## Out of scope

- Tax-loss harvesting / position-sizing advice — read-only recap.
- Intraday analysis — that's the daily briefs' job.
- Cross-asset class (FX/commodities/crypto) deep dives — only index-level context.
