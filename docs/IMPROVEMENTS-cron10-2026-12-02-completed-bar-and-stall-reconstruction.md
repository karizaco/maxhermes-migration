# IMPROVEMENTS — cron #10 `stock-screener-breadth-snapshot`

## 2026-12-02 — the pinned volatility bar was the one still FORMING at the fire clock, and a platform stall must be disclosed as a reconstruction

### Context — the 2026-12-02 14:00 ET fire

The window check passed (`fire-date: 2026-12-02`, `replay: no`) but reported **`stall_min: 61`**: the
platform dispatched the fire at 14:00:00 ET and did not hand the turn to the agent for 61 minutes,
so the turn actually began at ~15:01 ET with the session still running. The settled layer was
clean — shibui's newest ingested session **2026-12-01**, universe **891 names**, breadth **56.79%**
(percentile 51.0, `NORMAL`), divergence **-43.21 pp** (`NARROW`), advance/decline **493 / 396 / 2**,
ADL slope **+122.96/session**. The artifact was published, gated by
`tools/check_breadth_artifact.py` (0 failures) and delivered.

Two defects surfaced in the LIVE layer, both in the volatility pair.

### Defect 1 — the pinned bar was the one still FORMING at the fire clock

`breadth_metrics._vix_from_yahoo()` selected the bar stamped AT the fire clock:

```python
shared = [t for t in shared if t.time() <= want_time]
stamp = shared[-1]
```

A 5-minute bar stamped at T covers [T, T+5min) and is only a **CLOSED** bar at T+5min. At a
14:00:00 ET fire clock the bar stamped 14:00 was still forming, so the last closed bar is the one
stamped **13:55**. Measured on this fire:

| | helper published (14:00 bar, still forming) | last COMPLETED bar (13:55) |
|---|---|---|
| VIX | 18.57 | **18.63** |
| VIX3M | 20.49 | **20.54** |
| quote time labelled | `2026-12-02 14:00:00 ET` (the bar's START stamp) | `2026-12-02 14:00:00 ET` (the bar's CLOSE) |

On a delayed fire this is worse than a rounding difference: the published pair is a print from
**after** the fire — one that did not exist when the fire was dispatched. The quote-time label
was wrong for the same reason: it named the bar's start stamp, not the instant the bar closed.

### Defect 2 — the two symbols do not share every stamp

`^VIX` carries **129** bars on a session (it trades overnight) against **54** for `^VIX3M`. The
existing code already intersected the stamps (`set(map_a) & set(map_b)`), which is right — but the
defect was easy to reintroduce by reading each symbol's own "last bar before the clock". That
would mix two different moments, and a pair that mixes two moments is not a pair.

### The fix (in the repo, so it lands on the next fire with no `cron_update`)

1. `scripts/breadth_metrics.py` — a new module-level helper:

   ```python
   def _bar_is_complete(stamp, interval: str, want_dt) -> bool:
       if interval == "5m":
           return stamp + timedelta(minutes=5) <= want_dt
       return stamp <= want_dt
   ```

   and `pick()` now filters with it, so the pair is the last **closed** bar. `quote_time_et` is
   now the bar's **CLOSE** (`stamp + 5min`) for a 5m bar, with `session_bar_stamp_et` and the
   new `session_bar_close_et` both published so the reader can see which bar it was.
2. `scripts/test_breadth_completed_bar.py` — an offline test with no network access, asserting
   the completion rule (13:55 closed / 14:00 still forming), the daily-bar semantics, the
   quote-time convention, and the shared-stamp intersection. 7/7 checks.
3. `SKILL.md` §3.5.5 — the procedure now states the completed-bar rule, the shared-bar
   requirement, and the stall-is-a-degraded-source rule.

### Also fixed on this fire, and measured

- **A platform stall is a degraded source.** `stall_min: 61` means the live layer is a
  **reconstruction at the fire clock**, not a live capture: the bridge's `market-recap` would
  have served the ~15:05 tape rather than the fire's tape, so the whole live layer (33
  instruments) and the cross-asset block (11 instruments) were rebuilt from Yahoo's 5-minute bars
  pinned to the 13:55 stamp. The artifact says so in the banner, the tape block and the
  volatility block; the `session_mode` says reconstruction, not live print; and
  `degraded_sources: 2` (the Cboe 403 **and** the stall) matches the reply's `errors: 2`.
- **The Cboe delayed-quote CDN answered HTTP 403** (Cloudflare) for every User-Agent again —
  the Yahoo chart-API fallback is the only working route from this egress.
- **The divergence flip is real, not a data artifact.** -43.21 pp (`NARROW`) against +13.76 pp
  the session before is the index leg going from **2 of 5** to **5 of 5** above their own 20-DMA:
  SPY, QQQ and IWM all crossed up on 2026-12-01 (SPY +0.84%, QQQ +1.80%, IWM +0.70%, RSP +0.41%),
  while the universe's own breadth moved 53.76% -> 56.79%. Verified directly against
  `shibui.stock_quotes` JOIN `shibui.technical_indicators` for the five index ETFs.
- **The universe drifted 888 -> 891 names**, and today's rebuild of the 2026-11-30 session reads
  53.76% / 384-503-4 / +13.76 pp against the previous fire's published 53.49% / 380-504-4 /
  +13.49 pp. Published as-is with the delta disclosed in the flags, per the standing rule.
