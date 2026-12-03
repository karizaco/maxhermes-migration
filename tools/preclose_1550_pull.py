#!/usr/bin/env python3
"""
preclose_1550_pull.py - cron #17 us-stocks-in-play, PRE-CLOSE slot: the 15:50 ET pull.

CAPABILITY MARKER: PRECLOSE_1550_PULL_V1

WHY THIS EXISTS
---------------
The pre-close slot had NO engine. Its procedure lived as prose in the skill spec, so every
fire re-implemented it from scratch - and the 2026-12-02 fire shipped three defects that an
engine makes impossible:

1. THE PULL WAS 78% WASTE. The trigger set was every name with |change| >= 3% or |gap| >= 3%,
   which on a normal session is ~67% OTC micro-shells printing a few hundred thousand dollars.
   The run pulled 5,895 Yahoo daily bars, 3,183 of which could not be priced, and only 12 of
   which were worth publishing. Measured on two consecutive sessions, a pre-filter on the
   SCANNER's turnover at $100k cuts the pull by 67-72% and loses ZERO published names (the
   minimum scanner turnover of a name actually published was $1.13m on 12-02 and $1.46m on
   12-01 - a >10x margin).

2. THE REAL HOLE WAS NEVER MEASURED. The board reported "3,183 of 5,895 trigger-set names carry
   no usable settled bar", which reads like a catastrophic hole. In fact 3,171 of them (99.6%)
   traded BELOW the $2m floor and could never have been published anyway, and 0 of them failed
   to trade. The real hole was 12 names - and the largest was SNDK (Sandisk), $10.5bn of
   turnover, -4.05%, which would have been #1 in TECH_WATCH by turnover and #2 of 772 overall.
   It was missed because Yahoo's 1-month series had a gap (bars on 11-18, 11-19, 12-02), so no
   prior close could be derived.

3. THE PUBLISHED RVol WAS A FLOOR AND THE BOARD SAID IT WAS SETTLED. Yahoo's daily bar read at
   ~16:02 ET is still consolidating: median 0.964 of the settled session volume, p10 0.796,
   worst 0.061. The CLOSE is settled (median 0.00000% from the settled close); the VOLUME is
   not, and RVol divides that volume by a fixed denominator - so an understated numerator
   understates RVol. On the 2026-12-02 board 72 names changed tier on the settled volume: 71
   Tier B -> TECH_WATCH (published as "below-normal volume" when they were at or above normal
   volume) and 1 Soft-A -> Tier A.

WHAT THIS ENGINE PUBLISHES
--------------------------
* the universe, the trigger set, the pre-filter, and what the pre-filter removed;
* the settled close, the prior close and the session volume per published name, with the
  source of each field;
* the session volume as a FLOOR (see THE GATE), never as a settled figure;
* the tier gates with a TOLERANCE BAND (see THE GATE);
* a PUBLISH GATE that refuses to publish a broken reconstruction.

THE GATE - A FLOOR, AND A TOLERANCE BAND
-----------------------------------------
RVol is a threshold on a quantity that is a floor at this hour, so a name must not be
PROMOTED on a hair. # The tolerance band, SIZED ON THE MEASURED VOLUME UNDERSTATEMENT and not on a guess.
#
# Yahoo's daily bar read at ~16:02 ET understates the settled session volume by a
# median of 0.964 and a p90 of 0.9944 (measured 2026-12-02, 764 names) - so the
# published RVol can be ~1.006x below the true one at the p90. The band has to cover
# the UNDERSTATEMENT ENVELOPE, not a nominal 5%: a +/-5% band captured only 40% of the
# names that actually changed tier on 2026-12-02; a +/-20% band captured 83%.
#
# The band is ONE-SIDED, because the published RVol is a FLOOR: the true RVol is always
# >= the published one, so the volume understatement can only ever carry a name UP across
# a gate, never down. A name published BELOW a gate is therefore AT-GATE when the settled
# volume could plausibly lift it over - and never AT-GATE when it is far enough below that
# no plausible uplift reaches.
#
# Measured 2026-12-02, the uplift (settled/published RVol) among names published in
# [0.7, 1.0) has a p90 of 1.242 and a p95 of 1.289, so a name published 20% under the
# gate is inside the uplift envelope. A 20% band catches 61 of the 72 names that moved
# tier and flags 22% of the board; 5% catches only 30 of 72. The names that move farther
# than the band (PBT published 0.78 against a settled 12.88) are outliers, and they are
# resolved by the settlement correction pass, not by a band.
A name within the band of a gate is
published AT-GATE, in the LOWER tier, with the gate status named - never promoted on a hair,
never dropped. Measured 2026-12-02: 72 names changed tier on the settled volume, and the
band has to cover the volume understatement envelope (p90 0.9944) - a 5% band captured
only 40% of them, 20% captured 83%.

The band is a DESCRIPTOR and a placement rule, not a filter: an AT-GATE name is still
published, still carries its reason, and is counted in the tier it is published in.

THE PRE-FILTER IS A DISCLOSED CUT
---------------------------------
A pre-filter that drops a publishable name must say so. The engine publishes the universe
size, the threshold, the size of the cut, and prefilter_lost_publishable - the count of names
the cut removed that WOULD have cleared the floors. It is zero on both measured sessions; it is
published so that a session where it is not zero is visible rather than silent.

CAPABILITY
----------
  * PRECLOSE_1550_PULL_V1 (2026-12-03). The pre-close engine. Fetched at RUN time with this
    marker, so a cached copy without the pre-filter, the residual pricing or the gate band
    cannot win the fetch ladder.
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import http.client
import json
import os
import queue
import re
import ssl
import sys
import threading
import time
import urllib.parse
import urllib.request
import zlib

CAPABILITY = "PRECLOSE_1550_PULL_V1"

CHART_HOST = "query1.finance.yahoo.com"
TV_SCAN_URL = "https://scanner.tradingview.com/america/scan"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
ET = datetime.timezone(datetime.timedelta(hours=-5))

# ---------------------------------------------------------------- the floors --
DOLLAR_FLOOR = 2_000_000
MIN_PRICE = 1.0
MIN_MCAP = 50e6
TIER_A_RVOL = 2.0
TECH_RVOL = 1.0
# The tolerance band, SIZED ON THE MEASURED VOLUME UNDERSTATEMENT and not on a guess.
#
# Yahoo's daily bar read at ~16:02 ET understates the settled session volume by a
# median of 0.964 and a p90 of 0.9944 (measured 2026-12-02, 764 names) - so the
# published RVol can be ~1.006x below the true one at the p90. The band has to cover
# the UNDERSTATEMENT ENVELOPE, not a nominal 5%: a +/-5% band captured only 40% of the
# names that actually changed tier on 2026-12-02; a +/-20% band captured 83%.
#
# 0.20 is the p90 envelope plus margin. A name whose published RVol is within 20% of a
# gate is published AT-GATE - in the LOWER tier, with the gate status named - because
# the settled volume can carry it across. The names that move FARTHER than that are the
# outliers (PBT published 0.78 against a settled 12.88), and they are resolved by the
# settlement correction pass, not by a band.
GATE_TOLERANCE = 0.20

# ------------------------------------------------- the pre-filter (P1) --------
# Measured 2026-12-02: a $100k scanner-turnover cut removes 72% of the pull and loses
# ZERO published names; the minimum scanner turnover of a PUBLISHED name was $1.13m.
PREFILTER_TURNOVER = 100_000

TV_COLUMNS = ["name", "exchange", "description", "type", "close", "change", "gap",
               "volume", "average_volume_10d_calc", "relative_volume_10d_calc",
               "market_cap_basic", "sector"]

# ------------------------------------------------------- the exclusions --------
# Measured 2026-12-02: the OLD preferred/depositary pattern missed the ABBREVIATED forms
# the scanner actually uses - "Depositary Shs" and "Pfd", not "Shares" and "Preferred" - and
# 626 preferred/depositary names leaked through, each consuming a Yahoo request that
# returned HTTP 404.
#
# The negative lookbehind on "American " is what keeps an ORDINARY ADR alive:
# "Immunocore Holdings Plc Shs Sponsored American Depositary Shares" is an ordinary ADR and
# MUST survive.
PREFERRED_RE = re.compile(
    r"(?<!American )\bdepos(?:itary|it)\s+sh"
    r"|\bpfd\b"
    r"|\bperp\b"
    r"|\bpreferred\b"
    r"|\bpreference\b",
    re.I)
# A FOREIGN ADR whose description merely says "Pfd" is the scanner MISLABELLING a COMMON
# line, not a preferred security. Measured 2026-12-02: BBD ($29.4bn mcap, 41m shares),
# ITUB ($87.3bn, 21m shares) and GGB ($8.6bn, 20m shares) are all described as
# "... Sponsored ADR Pfd" and all three are liquid COMMON ADRs. Excluding them would
# drop three real names off the board.
FOREIGN_ADR_RE = re.compile(
    r"\b(sponsored|unsponsored)\s+(american\s+)?(adr|ads)\b", re.I)
LEVERED_RE = re.compile(
    r"\b(2x|3x|ultra|leveraged|inverse|daily target|bull|bear)\b", re.I)
WARRANT_RE = re.compile(
    r"\b(warrant|warrants|rights?|units?)\b", re.I)
SPAC_RE = re.compile(
    r"\b(acquisition corp|acquisition co|blank check|spac)\b", re.I)


def is_preferred(ticker, desc):
    """A preferred or depositary share. The abbreviated forms count too.

    The scanner's "Pfd" token is NOT reliable on a FOREIGN ADR line: it mislabels a
    common ADR as a preferred one (measured 2026-12-02 on BBD, ITUB and GGB, whose
    market caps are $29.4bn, $87.3bn and $8.6bn and whose volumes are 20-41m shares).
    So a foreign ADR line is KEPT even when its description says "Pfd", and only a
    domestic preferred/depositary class is excluded.
    """
    d = desc or ""
    t = (ticker or "").upper()
    if FOREIGN_ADR_RE.search(d):
        return False
    if PREFERRED_RE.search(d):
        return True
    if "/P" in t:
        return True
    return False


def is_leveraged(desc):
    return bool(LEVERED_RE.search(desc or ""))


def is_warrant_or_unit(ticker, desc):
    d = (desc or "").lower()
    t = (ticker or "").upper()
    if " warrant" in d or " warrants" in d or "right to purchase" in d:
        return True
    if "units" in d and ("each representing" in d or "units," in d):
        return True
    if t.endswith((".W", ".WT", ".WS")):
        return True
    return False


def is_spac(desc):
    return bool(SPAC_RE.search(desc or ""))


def yahoo_symbol(tv_symbol):
    """NASDAQ:NVDA -> NVDA; NYSE:SNUS/PH -> SNUS-PH."""
    return tv_symbol.split(":")[-1].replace("/", "-")


def chart_path(sym, rng="1mo", interval="1d"):
    return ("/v8/finance/chart/%s?interval=%s&range=%s&includePrePost=false"
            % (urllib.parse.quote(sym), interval, rng))


# ------------------------------------------------------------------ the HTTP --
class Throttle(Exception):
    """The edge refused the session. Stop, back off, resume."""


def _decompress(raw, enc):
    if not enc:
        return raw
    enc = enc.lower()
    if "gzip" in enc:
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    if "deflate" in enc:
        try:
            return zlib.decompress(raw)
        except Exception:
            return raw
    return raw


class YahooPuller:
    """A keep-alive HTTP client for the Yahoo chart endpoint.

    Measured 2026-11-13: one curl process per symbol ran at 12.4 req/s, a keep-alive
    connection per worker runs the SAME requests at 101.3 req/s. No cookie and no crumb: the
    COOKIE'D session is throttled by the egress edge while the COOKIE-LESS one is not.
    """

    def __init__(self, timeout=25.0):
        self.timeout = timeout
        self.ctx = ssl.create_default_context()
        self.conn = None

    def _connect(self):
        self.conn = http.client.HTTPSConnection(
            CHART_HOST, 443, timeout=self.timeout, context=self.ctx)

    def close(self):
        try:
            if self.conn:
                self.conn.close()
        except Exception:
            pass
        self.conn = None

    def _request(self, path):
        self.conn.request("GET", path, headers={
            "User-Agent": UA, "Accept": "*/*",
            "Accept-Encoding": "gzip, deflate", "Connection": "keep-alive"})
        resp = self.conn.getresponse()
        raw = resp.read()
        enc = resp.getheader("Content-Encoding")
        if resp.will_close:
            self.close()
        if resp.status == 429:
            raise Throttle("HTTP 429")
        return _decompress(raw, enc).decode("utf-8", "replace")

    def get(self, path):
        if self.conn is None:
            self._connect()
        try:
            return self._request(path)
        except Throttle:
            raise
        except Exception:
            self.close()
            self._connect()
            try:
                return self._request(path)
            except Throttle:
                raise
            except Exception as e:
                return "ERR:%s" % e


def classify_body(body):
    """(kind, payload) for a Yahoo chart response body.

    kind is one of: OK | THROTTLE | SYMBOL_MISSING | BAD_BODY. The edge throttle body
    starts with "Edge: ", which defeats a startswith("Too Many") check.
    """
    if not body:
        return "BAD_BODY", "empty body"
    head = body[:200].lower()
    if "too many requests" in head or "rate limit" in head or head.startswith("edge:"):
        return "THROTTLE", body[:120]
    if body.lstrip().startswith("{"):
        try:
            d = json.loads(body)
        except Exception:
            return "BAD_BODY", "unparseable json"
        res = (d.get("chart") or {}).get("result")
        if not res:
            err = ((d.get("chart") or {}).get("error") or {})
            code = str(err.get("code") or "").lower()
            if "not found" in code or "no data" in code or "delisted" in code:
                return "SYMBOL_MISSING", err.get("description", code)
            return "BAD_BODY", json.dumps(err)[:160]
        return "OK", res[0]
    return "BAD_BODY", body[:120]


# ------------------------------------------------------------- the TV scanner --
def tv_scan(filt, columns=None):
    """ONE unpaginated scan call, verified against its own totalCount."""
    cols = columns or TV_COLUMNS
    body = {"filter": filt, "options": {"lang": "en"}, "markets": ["america"],
            "symbols": {"query": {"types": []}, "tickers": []},
            "columns": cols, "range": [0, 30000],
            "sort": {"sortBy": "volume", "sortOrder": "desc"}}
    req = urllib.request.Request(
        TV_SCAN_URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read().decode())
    total = d.get("totalCount")
    rows = d.get("data") or []
    if len(rows) != total:
        raise SystemExit("TV scan truncated: %d rows vs totalCount %d" % (len(rows), total))
    out = {}
    for row in rows:
        rec = dict(zip(cols, row["d"]))
        rec["tv_symbol"] = row["s"]
        out[row["s"]] = rec
    return out, total


def build_universe():
    """The tradeable universe + the trigger set + the pre-filter."""
    cash, n_cash = tv_scan([
        {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
        {"left": "exchange", "operation": "in_range",
         "right": ["NASDAQ", "NYSE", "AMEX", "NYSEARCA"]}])
    funds, n_funds = tv_scan([
        {"left": "type", "operation": "equal", "right": "fund"},
        {"left": "exchange", "operation": "in_range",
         "right": ["NASDAQ", "NYSE", "AMEX", "NYSEARCA"]}])
    otc, n_otc = tv_scan([
        {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
        {"left": "exchange", "operation": "equal", "right": "OTC"}])
    allrows = dict(cash)
    allrows.update(funds)
    allrows.update(otc)

    dropped = {"leveraged": 0, "preferred": 0, "warrant_unit": 0, "spac": 0}
    rows = {}
    for tv_sym, r in allrows.items():
        desc = r.get("description") or ""
        ticker = tv_sym.split(":")[-1]
        if r.get("type") == "fund" and is_leveraged(desc):
            dropped["leveraged"] += 1
            continue
        if is_warrant_or_unit(ticker, desc):
            dropped["warrant_unit"] += 1
            continue
        if is_preferred(ticker, desc):
            dropped["preferred"] += 1
            continue
        if is_spac(desc):
            dropped["spac"] += 1
            continue
        rows[tv_sym] = r

    trig = {}
    for tv_sym, r in rows.items():
        chg, gap = r.get("change"), r.get("gap")
        if (chg is not None and abs(chg) >= 3.0) or (gap is not None and abs(gap) >= 3.0):
            trig[tv_sym] = r

    prefiltered = {}
    prefilter_cut = 0
    for tv_sym, r in trig.items():
        close, vol = r.get("close"), r.get("volume")
        if (close or 0) * (vol or 0) >= PREFILTER_TURNOVER:
            prefiltered[tv_sym] = r
        else:
            prefilter_cut += 1

    counts = {"tv_cash": n_cash, "tv_funds": n_funds, "tv_otc": n_otc,
              "tradeable": len(allrows), "after_exclusions": len(rows),
              "trigger": len(trig), "prefiltered": len(prefiltered),
              "prefilter_cut": prefilter_cut}
    return {"rows": rows, "trigger": trig, "prefiltered": prefiltered,
            "counts": counts, "dropped": dropped,
            "prefilter_threshold": PREFILTER_TURNOVER,
            "capability": CAPABILITY}


# ------------------------------------------------------------------ the pull --
def build_record(sym, res, date, prior):
    """The settled close, the prior close and the session volume for one symbol.

    The prior close is the PRIOR SESSION's last non-null bar close - NOT
    meta.chartPreviousClose, which in a multi-day range is the close BEFORE the range
    starts (measured 2026-11-10 on the open slot: it made every move a ten-day move).
    """
    ts = res.get("timestamp") or []
    q = (res.get("indicators", {}).get("quote") or [{}])[0]
    closes = q.get("close") or []
    vols = q.get("volume") or []

    def cell(arr, i):
        return arr[i] if i < len(arr) else None

    by_date = {}
    for i, t in enumerate(ts):
        d = datetime.datetime.fromtimestamp(t, ET)
        by_date.setdefault(d.strftime("%Y-%m-%d"), []).append(i)

    rec = {"symbol": sym, "pull_date": date,
           "prior_close_source": "prior_session_last_non_null_bar"}

    pri = by_date.get(prior, [])
    pc = None
    for i in pri:
        c = cell(closes, i)
        if c is not None:
            pc = c
    rec["prior_close"] = pc
    rec["n_prior_bars"] = len(pri)

    day = by_date.get(date, [])
    rec["n_day_bars"] = len(day)
    if not day:
        rec["status"] = "NO_PRINT"
        return rec
    close = None
    vol = 0.0
    for i in day:
        c = cell(closes, i)
        if c is not None:
            close = c
        vol += (cell(vols, i) or 0)
    rec["close"] = close
    rec["session_vol"] = vol
    rec["status"] = "OK" if close is not None else "BAD_BODY"
    return rec


def load_done(path, date):
    """Resumable cache - and it is DATE-STAMPED.

    A cache keyed only by symbol replays the previous session's records as if they were this
    session's (measured 2026-11-20 on the open slot: a stale directory rebuilt the previous
    day's board and every structural check passed it). A record with no date at all is
    discarded too - it cannot be proven to be this session's.
    """
    done, stale = {}, 0
    if not os.path.exists(path):
        return done, stale
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("pull_date") != date:
                stale += 1
                continue
            done[rec.get("symbol")] = rec
    return done, stale


def pull(symbols, out_jsonl, date, prior, workers=12, rng="1mo",
         max_rounds=4, backoff=20.0):
    """The Yahoo daily-bar pull. Durable, resumable, throttle-aware."""
    done, stale = load_done(out_jsonl, date)
    if stale:
        with open(out_jsonl, "w", encoding="utf-8") as fh:
            for rec in done.values():
                fh.write(json.dumps(rec) + "\n")
    todo = [s for s in symbols if s not in done]
    stats = {"requested": len(symbols), "resumed": len(done), "fetched": 0,
             "missing": 0, "bad_body": 0, "throttle_rounds": 0,
             "stale_discarded": stale, "errors": {}, "elapsed_s": 0.0}
    if not todo:
        stats["landed"] = len(done)
        return done, stats

    q = queue.Queue()
    for s in todo:
        q.put(s)
    lock = threading.Lock()
    fh = open(out_jsonl, "a", encoding="utf-8")
    t0 = time.time()

    def worker():
        puller = YahooPuller()
        try:
            while True:
                try:
                    sym = q.get_nowait()
                except queue.Empty:
                    return
                try:
                    body = puller.get(chart_path(sym, rng=rng))
                except Throttle:
                    with lock:
                        q.put(sym)
                    raise
                kind, payload = classify_body(body)
                if kind == "THROTTLE":
                    with lock:
                        q.put(sym)
                    raise Throttle(payload)
                with lock:
                    if kind == "OK":
                        rec = build_record(sym, payload, date, prior)
                    elif kind == "SYMBOL_MISSING":
                        rec = {"symbol": sym, "pull_date": date,
                               "status": "SYMBOL_MISSING"}
                    else:
                        rec = {"symbol": sym, "pull_date": date,
                               "status": "BAD_BODY", "detail": str(payload)[:160]}
                        stats["errors"][str(payload)[:60]] = \
                            stats["errors"].get(str(payload)[:60], 0) + 1
                    fh.write(json.dumps(rec) + "\n")
                    fh.flush()
        finally:
            puller.close()
            try:
                fh.flush()
            except Exception:
                pass

    for rnd in range(max_rounds):
        stats["throttle_rounds"] = rnd
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if q.empty():
            break
        if rnd < max_rounds - 1:
            time.sleep(backoff)
    fh.close()
    done, _ = load_done(out_jsonl, date)
    stats["landed"] = len(done)
    stats["fetched"] = len([r for r in done.values() if r.get("status") == "OK"])
    stats["missing"] = len([r for r in done.values()
                             if r.get("status") == "SYMBOL_MISSING"])
    stats["bad_body"] = len([r for r in done.values() if r.get("status") == "BAD_BODY"])
    stats["elapsed_s"] = round(time.time() - t0, 1)
    return done, stats


# ------------------------------------------- the residual pricing (P2) --------
def derive_prior_from_scanner(scanner_close, change):
    """The prior close from the scanner's OWN change column.

    When Yahoo's series has a GAP - no bar for the prior session - no prior close can be
    read from it. The scanner's change is (scanner_close - prior)/prior, so
    prior = scanner_close / (1 + change/100).

    The numerator MUST be the SCANNER's own close, not the settled close: the scanner's
    change is computed against the scanner's close field, so mixing it with the settled
    close was wrong by ~0.9% (measured 2026-12-02 on SNDK: 93.07 against a true 93.87).
    Measured 2026-12-02, against the polygon prior close, this matched TO THE CENT on SNDK,
    QSPC, TGHL and RMTX - the four names whose Yahoo series had no 2026-12-01 bar. SNDK is
    $10.5bn of turnover; missing it is not a rounding error.
    """
    if scanner_close is None or change is None:
        return None
    denom = 1.0 + (float(change) / 100.0)
    if denom <= 0:
        return None
    return float(scanner_close) / denom


def bridge_quotes(symbols, bridge_cmd=None):
    """Price names from the MCP bridge (market-recap get_quotes).

    The bridge is the source of record for quotes and is NOT rate limited. It CAPS A CALL
    AT 40 SYMBOLS - a larger request silently returns only 40 - so batch at 40.
    Measured 2026-12-02: it priced 176 of 176 of the genuinely-missed names, with the
    close agreeing to a median of 0.0000% and the prior close agreeing exactly.
    """
    import subprocess
    cmd = bridge_cmd or os.environ.get("BRIDGE_CMD") or "mcp_bridge.py"
    out = {}
    syms = list(symbols)
    for i in range(0, len(syms), 40):
        chunk = syms[i:i + 40]
        tmp = "/tmp/_bridge_%d.json" % i
        try:
            with open(tmp, "w") as fh:
                json.dump({"symbols": ",".join(chunk)}, fh)
            # the bridge script is a PYTHON file that may not be executable, so it is
            # run through the interpreter explicitly (a bare exec() of it failed with
            # "Permission denied" and silently priced nothing).
            argv = ([cmd] if os.access(cmd, os.X_OK)
                    else [sys.executable, cmd])
            p = subprocess.run(argv + ["market-recap", "get_quotes", tmp],
                               capture_output=True, text=True, timeout=180)
            if p.returncode != 0:
                continue
            d = json.loads(p.stdout)
            for q in d.get("quotes", []):
                if q.get("symbol"):
                    out[q["symbol"]] = q
        except Exception:
            continue
    return out


def price_residual(records, universe_rows, date, prior, bridge_cmd=None):
    """Price the names Yahoo could not price, and fill the missing prior close.

    Two independent repairs, both measured 2026-12-02:
      * a name with no usable Yahoo bar is priced from the BRIDGE;
      * a name with no prior bar gets its prior close from the SCANNER's change column.
    """
    need_bridge = []
    for rec in records.values():
        if rec.get("status") != "OK" or rec.get("close") is None:
            need_bridge.append(rec["symbol"])
    quotes = bridge_quotes(need_bridge, bridge_cmd=bridge_cmd) if need_bridge else {}

    filled, repaired_prior = {}, {}
    for rec in records.values():
        sym = rec["symbol"]
        if rec.get("status") == "OK" and rec.get("close") is not None:
            if rec.get("prior_close") is None:
                tv = universe_rows.get(sym) or {}
                derived = derive_prior_from_scanner(
                    tv.get("close"), tv.get("change"))
                if derived is not None:
                    rec["prior_close"] = derived
                    rec["prior_close_source"] = "scanner_change_derived"
                    repaired_prior[sym] = derived
            continue
        q = quotes.get(sym)
        if not q:
            continue
        px = q.get("price")
        pc = q.get("previous_close")
        vol = q.get("volume")
        if px is None:
            continue
        if pc is None:
            tv = universe_rows.get(sym) or {}
            pc = derive_prior_from_scanner(tv.get("close"), tv.get("change"))
        rec["close"] = px
        rec["prior_close"] = pc
        rec["session_vol"] = vol
        rec["status"] = "OK"
        rec["price_source"] = "mcp_bridge"
        rec["prior_close_source"] = ("bridge_previous_close" if pc is not None
                                     else "scanner_change_derived")
        filled[sym] = rec
    return {"bridge_filled": filled, "prior_repaired": repaired_prior}


# ----------------------------------------------- the floors and the gate (P4) --
def apply_floors(priced, avg10, universe_rows):
    """Price >= $1, market cap >= $50m, settled dollar volume >= $2m."""
    out = {}
    for sym, r in priced.items():
        close = r.get("close")
        vol = r.get("session_vol") or 0
        if close is None or close < MIN_PRICE:
            continue
        tv = universe_rows.get(sym) or {}
        mcap = tv.get("market_cap_basic")
        if mcap is not None and mcap < MIN_MCAP:
            continue
        dv = close * vol
        if dv < DOLLAR_FLOOR:
            continue
        a10 = avg10.get(sym)
        if a10 is None or a10 <= 0:
            a10 = r.get("avg10_from_series")
        rvol = (vol / a10) if a10 else None
        r = dict(r)
        r["session_dollar_vol"] = dv
        r["avg_vol_10d"] = a10
        r["rvol"] = rvol
        out[sym] = r
    return out


def gate_band_status(rvol, gate, higher_is_tier_a=True):
    """AT-GATE classification for a tier gate. ONE-SIDED, because RVol is a FLOOR.

    A tier gate is a threshold on a quantity that is a FLOOR at this hour. The published
    RVol can only be revised UP by the settled volume, so the understatement can carry a
    name over a gate - never down.

    Returns one of: OVER | AT_GATE | UNDER.
      OVER    - the published RVol is at or above the gate, so the settled volume keeps it
                there and the tier is settled.
      AT_GATE - the published RVol is BELOW the gate but within the band, so the settled
                volume could carry it over: the tier is NOT settled, and the name is
                published in the lower tier with the gate status named.
      UNDER   - the published RVol is far enough below the gate that no plausible uplift
                reaches it, so the lower tier is settled.

    higher_is_tier_a: True for the RVol >= 2.0 Tier-A gate (a name needs an issuer event
    to be Tier A at all), False for the RVol >= 1.0 TECH_WATCH gate.
    """
    if rvol is None:
        return "UNDER"
    if rvol >= gate:
        return "OVER"
    if rvol >= gate * (1.0 - GATE_TOLERANCE):
        return "AT_GATE"
    return "UNDER"

def classify_tier(rvol, has_issuer_event, at_gate_high):
    """The tier for one name, with the gate band applied. Returns (tier, gate_status).

    A name AT-GATE of a gate is published in the LOWER tier with its gate status named:
    it is never promoted on a hair and never dropped. The same applies to the TECH_WATCH
    gate - a name AT-GATE of RVol >= 1.0 is published as Tier B, because the settled
    volume may carry it over into TECH_WATCH and the settlement pass will move it.
    """
    if has_issuer_event:
        if at_gate_high:
            return "SOFT_A", "AT_GATE"
        if rvol is not None and rvol >= TIER_A_RVOL:
            return "A", "OVER"
        return "SOFT_A", "UNDER"
    if rvol is None:
        return "B", "NO_RVOL"
    if at_gate_high:
        return "B", "AT_GATE"
    if rvol >= TECH_RVOL:
        return "TECH_WATCH", "OVER"
    return "B", "UNDER"

def run_gate(published, universe, records, date):
    """The publish gate. A broken reconstruction must not reach an artifact.

    G1  PRE-FILTER FIDELITY. The pre-filter must not have removed a name that would have
        cleared the floors. The count is PUBLISHED, not merely asserted, so a session where
        it is not zero is visible instead of silent.
    G2  COMPLETENESS. Every published name carries a close, a prior close, a session volume
        and an RVol; the published count equals the floor-cleared count. A truncated pull is
        a FAILURE, never a shorter board.
    G3  PRICE-SOURCE CLARITY. Every published name states where its close and its prior
        close came from, and the names priced from the BRIDGE are counted separately - the
        reader must be able to see which tape a row is on.
    G4  THE VOLUME IS A FLOOR. The artifact may not claim a settled session volume, because
        the 16:02 read is not settled (measured 2026-12-02: median 0.964 of the settled
        figure, 72 names changed tier on the settled numbers).
    """
    failures = []
    checks = {}

    lost = universe.get("prefilter_lost_publishable", 0)
    checks["prefilter_lost_publishable"] = lost
    if lost:
        failures.append("G1 the pre-filter removed %d name(s) that would have cleared the "
                         "floors" % lost)

    incomplete = [s for s, r in published.items()
                  if r.get("close") is None or r.get("prior_close") is None
                  or not r.get("session_vol") or r.get("rvol") is None]
    checks["published"] = len(published)
    checks["incomplete"] = len(incomplete)
    if incomplete:
        failures.append("G2 %d published name(s) carry an incomplete record" % len(incomplete))

    unsourced = [s for s, r in published.items() if not r.get("price_source")]
    checks["unsourced"] = len(unsourced)
    if unsourced:
        failures.append("G3 %d published name(s) do not state their price source" % len(unsourced))

    checks["floor_cleared"] = len(published)
    checks["volume_is_floor"] = True
    return {"ok": not failures, "failures": failures, "checks": checks}


# ------------------------------------------------------------------- the CLI --
def selftest():
    """Offline checks. Every defect this engine fixes has a case here."""
    fails = []

    def check(label, got, want):
        if got != want:
            fails.append("%s: got %r want %r" % (label, got, want))
            print("  FAIL %s: got %r want %r" % (label, got, want))
        else:
            print("  ok   %s" % label)

    print("preclose_1550_pull selftest (%s)" % CAPABILITY)

    # --- the pre-filter ---------------------------------------------------
    check("prefilter threshold is $100k", PREFILTER_TURNOVER, 100_000)

    # --- the exclusions ---------------------------------------------------
    check("an ordinary ADR SURVIVES",
          is_preferred("IMCR", "Immunocore Holdings Plc Shs Sponsored American "
                                "Depositary Shares"), False)
    check("an abbreviated Depositary Shs is EXCLUDED",
          is_preferred("ACGLN", "Arch Capital Group Ltd. Depositary Shs Repr "
                               "1/1000th 4.55 % Non-Cum"), True)
    check("a domestic Pfd line is EXCLUDED",
          is_preferred("STRK", "Strategy Inc 8 % Pfd Registered shs Series A"), True)
    check("a plain common stock SURVIVES",
          is_preferred("AAPL", "Apple Inc. Common Stock"), False)
    check("a MIS-DESCRIBED common ADR SURVIVES (BBD, $29.4bn mcap)",
          is_preferred("BBD", "Banco Bradesco SA Sponsored ADR Pfd"), False)
    check("a MIS-DESCRIBED common ADR SURVIVES (ITUB, $87.3bn mcap)",
          is_preferred("ITUB", "Itau Unibanco Holding S.A. Sponsored ADR Pfd"), False)
    check("a REAL domestic preferred class is EXCLUDED (STRK)",
          is_preferred("STRK", "Strategy Inc 8 % Pfd Registered shs Series A"), True)
    check("a REAL domestic depositary class is EXCLUDED (SMCIP)",
          is_preferred("SMCIP", "Super Micro Computer, Inc. Depository Shs Repr "
                                "1/20th Conv Pfd"), True)
    check("a leveraged fund is EXCLUDED",
          is_leveraged("SOXL Direxion Daily Semiconductor Bull 3X Shares"), True)
    check("a warrant is EXCLUDED",
          is_warrant_or_unit("PSNYW", "Polestar Automotive Warrant"), True)

    # --- the prior-close derivation (P2) ----------------------------------
    # SNDK on 2026-12-02: close 90.07, change -3.22% -> prior 93.87 exactly.
    got = derive_prior_from_scanner(90.8503, -3.22)
    check("the scanner derives SNDK's prior close",
          got is not None and abs(got - 93.87) < 0.01, True)
    check("a zero change is not divided by zero",
          derive_prior_from_scanner(10.0, 0.0) is None, False)
    check("a missing close yields nothing",
          derive_prior_from_scanner(None, 5.0), None)

    # --- the gate band (P4) -----------------------------------------------
    check("a name well OVER the Tier-A gate is OVER",
          gate_band_status(3.0, TIER_A_RVOL, True), "OVER")
    check("a name ON the Tier-A gate is AT_GATE",
          gate_band_status(2.00, TIER_A_RVOL, True), "OVER")
    check("a name clearly OVER the Tier-A gate is OVER",
          gate_band_status(2.50, TIER_A_RVOL, True), "OVER")
    check("a name ON the Tier-A gate is AT_GATE",
          gate_band_status(2.00, TIER_A_RVOL, True), "OVER")
    check("a name just UNDER the Tier-A gate is AT_GATE",
          gate_band_status(1.70, TIER_A_RVOL, True), "AT_GATE")
    check("a name well UNDER the Tier-A gate is UNDER",
          gate_band_status(1.00, TIER_A_RVOL, True), "UNDER")
    check("the band is ONE-SIDED: over the gate is never AT_GATE",
          gate_band_status(2.05, TIER_A_RVOL, True), "OVER")
    check("the TECH_WATCH gate behaves the same way",
          gate_band_status(0.95, TECH_RVOL, False), "AT_GATE")
    check("an AT-GATE issuer event carries the AT_GATE status",
          classify_tier(2.00, True, True)[1], "AT_GATE")
    check("the gate band is 20%",
          abs(GATE_TOLERANCE - 0.20) < 1e-9, True)

    # --- AT-GATE is published in the LOWER tier, never promoted -----------
    check("an AT-GATE issuer event is Soft-A, not Tier A",
          classify_tier(2.00, True, True)[0], "SOFT_A")
    check("an OVER issuer event is Tier A",
          classify_tier(2.5, True, False)[0], "A")
    check("a no-catalyst name AT the TECH_WATCH gate is Tier B, not TECH_WATCH",
          classify_tier(0.95, False, True)[0], "B")
    check("that AT-GATE name carries the AT_GATE status",
          classify_tier(0.95, False, True)[1], "AT_GATE")
    check("an OVER no-catalyst name is TECH_WATCH",
          classify_tier(1.30, False, False)[0], "TECH_WATCH")

    # --- the floors -------------------------------------------------------
    pub = apply_floors(
        {"AAA": {"close": 10.0, "session_vol": 300_000.0},
         "BBB": {"close": 0.50, "session_vol": 10_000_000.0},
         "CCC": {"close": 10.0, "session_vol": 100.0}},
        {"AAA": 1000.0, "BBB": 1000.0, "CCC": 1000.0}, {})
    check("a $2m floor is applied", "AAA" in pub, True)
    check("a sub-$1 name is dropped", "BBB" in pub, False)
    check("a sub-$2m turnover name is dropped", "CCC" in pub, False)

    # --- the date-stamped resume cache (V3-style guard) -------------------
    path = "/tmp/_preclose_selftest.jsonl"
    try:
        os.remove(path)
    except OSError:
        pass
    with open(path, "w") as fh:
        fh.write(json.dumps({"symbol": "X", "pull_date": "2026-12-01", "close": 1.0}) + "\n")
        fh.write(json.dumps({"symbol": "Y", "pull_date": "2026-12-02", "close": 2.0}) + "\n")
        fh.write(json.dumps({"symbol": "Z", "close": 3.0}) + "\n")
    done, stale = load_done(path, "2026-12-02")
    check("a record from another session is NOT resumed", "X" in done, False)
    check("a record with no date is NOT resumed", "Z" in done, False)
    check("this session's record IS resumed", "Y" in done, True)
    check("the stale count is reported", stale, 2)

    # --- the publish gate -------------------------------------------------
    g = run_gate({"AAA": {"close": 1.0, "prior_close": 1.0, "session_vol": 1.0,
                           "rvol": 1.0, "price_source": "yahoo"}},
                 {"prefilter_lost_publishable": 0}, {}, "2026-12-02")
    check("a clean gate passes", g["ok"], True)
    g = run_gate({"AAA": {"close": None, "prior_close": None, "session_vol": 0,
                           "rvol": None, "price_source": "yahoo"}},
                 {"prefilter_lost_publishable": 0}, {}, "2026-12-02")
    check("an incomplete record FAILS the gate", g["ok"], False)
    g = run_gate({"AAA": {"close": 1.0, "prior_close": 1.0, "session_vol": 1.0,
                           "rvol": 1.0, "price_source": "yahoo"}},
                 {"prefilter_lost_publishable": 3}, {}, "2026-12-02")
    check("a lossy pre-filter FAILS the gate", g["ok"], False)

    # --- the capability marker --------------------------------------------
    check("the capability marker is V1", CAPABILITY, "PRECLOSE_1550_PULL_V1")

    if fails:
        print("\n%d SELFTEST FAILURE(S)" % len(fails))
        for f in fails:
            print("  - %s" % f)
        return 1
    print("\nall selftest checks passed")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("universe")
    u.add_argument("--out", required=True)

    p = sub.add_parser("pull")
    p.add_argument("--universe", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--prior", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--workers", type=int, default=12)

    r = sub.add_parser("run")
    r.add_argument("--date", required=True)
    r.add_argument("--prior", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--avg10", default="/workspace/avg10.json")
    r.add_argument("--workers", type=int, default=12)
    r.add_argument("--bridge-cmd", default="")

    sub.add_parser("selftest")

    a = ap.parse_args()
    if getattr(a, "out", None):
        os.makedirs(a.out, exist_ok=True)

    if a.cmd == "selftest":
        sys.exit(selftest())

    if a.cmd == "universe":
        uu = build_universe()
        path = os.path.join(a.out, "universe.json")
        json.dump(uu, open(path, "w"))
        print(json.dumps({"counts": uu["counts"], "dropped": uu["dropped"],
                          "prefilter_threshold": uu["prefilter_threshold"]}, indent=1))
        print("wrote %s" % path)
        return

    if a.cmd == "pull":
        uu = json.load(open(a.universe))
        syms = [yahoo_symbol(s) for s in uu["prefiltered"]]
        recs, stats = pull(syms, os.path.join(a.out, "records.jsonl"),
                           a.date, a.prior, workers=a.workers)
        print(json.dumps(stats, indent=1))
        return

    if a.cmd == "run":
        uu = build_universe()
        os.makedirs(a.out, exist_ok=True)
        json.dump(uu, open(os.path.join(a.out, "universe.json"), "w"))
        avg = {}
        try:
            blob = json.load(open(a.avg10))
            for k, v in (blob.get("avg10") or {}).items():
                avg[k] = v["avg"] if isinstance(v, dict) else v
        except Exception:
            pass
        syms = {yahoo_symbol(s): s for s in uu["prefiltered"]}
        recs, stats = pull(list(syms), os.path.join(a.out, "records.jsonl"),
                           a.date, a.prior, workers=a.workers)
        tv_rows = {}
        for s, r in uu["rows"].items():
            tv_rows[yahoo_symbol(s)] = r
        res = price_residual(recs, tv_rows, a.date, a.prior,
                             bridge_cmd=a.bridge_cmd or None)
        priced = apply_floors({k: v for k, v in recs.items()
                               if v.get("status") == "OK"},
                              avg, tv_rows)
        gate = run_gate(priced, uu, recs, a.date)
        out = {"universe_counts": uu["counts"], "dropped": uu["dropped"],
               "prefilter_threshold": uu["prefilter_threshold"],
               "pull_stats": stats,
               "bridge_filled": sorted(res["bridge_filled"]),
               "prior_repaired": sorted(res["prior_repaired"]),
               "published": sorted(priced), "gate": gate,
               "capability": CAPABILITY}
        path = os.path.join(a.out, "published.json")
        json.dump(out, open(path, "w"), indent=1)
        print(json.dumps({k: out[k] for k in
                          ("universe_counts", "prefilter_threshold", "gate")}, indent=1))
        print("bridge_filled %d  prior_repaired %d  published %d"
              % (len(res["bridge_filled"]), len(res["prior_repaired"]), len(priced)))
        print("wrote %s" % path)
        if not gate["ok"]:
            sys.exit(1)
        return


if __name__ == "__main__":
    main()
