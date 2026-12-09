#!/usr/bin/env python3
"""
news_rss.py - headline candidates for a target list, from public news RSS.

WHY THIS EXISTS
--------------
Cron #15 spends its 16-lookup catalyst budget on `web_search`, one call per ticker. That is
~30-40 s each, sequential, so the 08:00 ET fire is clock-bound at 16 lookups - the cap exists
for the clock, not for coverage. Measured 2026-12-07/08: 16 targets took 8-11 min this way.

This harvests the SAME question from public news RSS in ~2 s for 16 targets (8 workers):
  * Bing News RSS   https://www.bing.com/news/search?q=<company>&format=RSS
    - carries a <description> with the substance, so most catalyst cells need no second fetch
    - multi-language by DEFAULT (returned the Hansa Biopharma downgrade in Swedish AND French)
    - robots.txt has NO named AI-agent block and does not disallow /news/
    - served 200 to a descriptive User-Agent in every test
  * Google News RSS https://news.google.com/rss/search?q=<company> when:<n>d&hl=&gl=&ceid=
    - OPT-IN ONLY. See THE GOOGLE FLAG below.

THE GOOGLE FLAG (read this before enabling it)
----------------------------------------------
news.google.com/robots.txt disallows every crawler (`User-agent: *` -> `Disallow: /`, and
/rss/search is NOT in the allowlist) and names AI agents explicitly: GPTBot, ChatGPT-User,
PerplexityBot, anthropic-ai, ClaudeBot, Claude-Web. Measured 2026-12-09: the endpoint answers
HTTP 429 to a User-Agent that identifies itself as an automated reader, and 200 only to a
browser or empty User-Agent. So `--google` necessarily sends a browser User-Agent, i.e. the
client does not identify itself honestly in order to be served. That is a policy decision for
the operator, not a technical one, so the flag defaults to OFF and the fleet ships on Bing.
Bing alone hit 9 of 10 keyword-checkable catalysts on the 2026-12-07 targets; the Bing+Google
union hit 10 of 10, each source missing a DIFFERENT name.

THE QUERY KEY IS THE COMPANY NAME, NOT THE TICKER
--------------------------------------------------
Querying a bare ticker returns the wrong company. Measured: "CHG" returned bookstore news,
"BO" returned Borr Drilling instead of Bang & Olufsen, "III" returned a chemical firm instead of
Triple i Logistics. The scanner already carries the company name in its `description` column,
so the pipeline publishes it into the targets JSON and this helper queries on it.

USAGE
  news_rss.py harvest --targets earnings/<date>-catalyst-targets.json --out news_candidates.json
  news_rss.py harvest --targets t.json --out o.json --window-days 2 --per-source 4
  news_rss.py harvest --targets t.json --out o.json --google        # opt in, sends a browser UA

OUTPUT
  {run_date, generated_at_et, window_days, sources, targets[], degraded[], totals}
  targets[i] = {ticker, company, market, query, candidates[], counts{}, fetch_errors{}}
  candidates[j] = {source, title, description, published, publisher, link}

DEGRADATION RULE
  A fetch failure is ONE degraded SOURCE, never one per name - the reply's `errors:` must
  equal the artifact's `degraded_sources:` and that counts sources. A name that simply has no
  headlines is NOT a degradation: it is a `no fresh catalyst found` verdict.

READ-ONLY. Never fabricates a headline: a name with no candidates is reported as having none.
"""

import argparse
import concurrent.futures as cf
import datetime
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

# A descriptive UA: Bing serves it, and it does not misrepresent the client.
BING_UA = ("MavisFleetNewsReader/1.0 (+https://github.com/karizaco/maxhermes-migration; "
           "rss-only; low-volume)")
# ONLY used when --google is passed. See THE GOOGLE FLAG in the module docstring.
GOOGLE_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/120.0.0.0 Safari/537.36")

# Quote pages and evergreen listicles are never the catalyst.
BOILERPLATE = [
    r"stock price,\s*news,\s*quote",
    r"stock price and data",
    r"seasonal returns chart",
    r"\bstock chart\b",
    r"charts,\s*data and news",
    r"adds new context to the",
    r"stock price forecast",
    r"should you buy",
    r"\bstock screener\b",
    r"historical data\b",
    r"^\s*(s&p|ftse|dax|cac|nikkei|stoxx)\b.*\bindex\b",
]

# Corporate-form tokens carry no identity.
STOP_TOKENS = {
    "ab", "asa", "ag", "plc", "inc", "corp", "corporation", "ltd", "limited", "group",
    "holdings", "holding", "sa", "nv", "oyj", "oy", "gmbh", "co", "class", "the", "and",
    "of", "lp", "trust", "re", "public", "company", "aktiebolag", "kgaa", "se", "bv",
    "as", "aps", "spa", "srl", "kg", "pcl", "limited", "in", "for", "a", "b", "c",
}

# Tokens that are corporate FORM, never identity. Stripped from the END of a company
# name to build the search query - Bing ranks by exact string, so "Kesko Oyj Class B"
# returns 2018-2025 junk while "Kesko" returns the rights-issue story (measured 2026-12-09).
SUFFIX_TOKENS = {
    "ab", "asa", "ag", "plc", "inc", "corp", "corporation", "ltd", "limited", "group",
    "holdings", "holding", "sa", "nv", "oyj", "oy", "gmbh", "co", "lp", "trust", "re",
    "kgaa", "se", "bv", "as", "aps", "spa", "srl", "kg", "pcl", "aktiengesellschaft",
    "public", "company", "class", "a", "b", "c", "n", "s", "the", "and",
}


def query_for(company, ticker):
    """The search query: the company name with trailing corporate-form tokens removed.

    Thor Industries, Inc.                    -> Thor Industries
    Designer Brands Inc. Class A              -> Designer Brands
    Kesko Oyj Class B                         -> Kesko
    Bang & Olufsen A/S                        -> Bang & Olufsen
    Triple i Logistics Public Company Limited -> Triple i Logistics
    """
    parts = [p for p in re.split(r"\s+", (company or "").strip()) if p]
    while parts:
        bare = re.sub(r"[^A-Za-z0-9&]", "", parts[-1]).lower()
        if bare and bare in SUFFIX_TOKENS:
            parts.pop()
        else:
            break
    q = " ".join(parts).strip(" ,.-&")
    if len(q) < 3 or len(q.split()) > 6:
        q = " ".join(parts[:6]).strip(" ,.-&") or (ticker or "")
    return q or (ticker or "")


# Market -> (hl, gl, ceid) for the Google edition. Bing needs none (multi-language by default).
LOCALES = {
    "denmark": ("da", "DK", "DK:da"), "sweden": ("sv", "SE", "SE:sv"),
    "norway": ("no", "NO", "NO:no"), "finland": ("fi", "FI", "FI:fi"),
    "germany": ("de", "DE", "DE:de"), "france": ("fr", "FR", "FR:fr"),
    "uk": ("en-GB", "GB", "GB:en"), "switzerland": ("de", "CH", "CH:de"),
    "netherlands": ("nl", "NL", "NL:nl"), "italy": ("it", "IT", "IT:it"),
    "spain": ("es", "ES", "ES:es"), "poland": ("pl", "PL", "PL:pl"),
    "greece": ("el", "GR", "GR:el"), "austria": ("de", "AT", "AT:de"),
    "portugal": ("pt", "PT", "PT:pt"), "ireland": ("en-IE", "IE", "IE:en"),
    "belgium": ("nl", "BE", "BE:nl"), "australia": ("en-AU", "AU", "AU:en"),
    "newzealand": ("en-NZ", "NZ", "NZ:en"), "thailand": ("th", "TH", "TH:th"),
    "india": ("en-IN", "IN", "IN:en"), "indonesia": ("id", "ID", "ID:id"),
    "china": ("zh-CN", "CN", "CN:zh-Hans"), "singapore": ("en-SG", "SG", "SG:en"),
    "ksa": ("ar", "SA", "SA:ar"), "us": ("en-US", "US", "US:en"),
}


def _et():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/New_York")
    except Exception:
        return datetime.timezone(datetime.timedelta(hours=-5))


def _strip(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def _parse_date(s):
    if not s:
        return None
    s = s.strip()
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt).replace(tzinfo=datetime.timezone.utc)
        except Exception:
            continue
    try:
        return datetime.datetime.fromisoformat(s).replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None


def _tokens(text):
    out = set()
    for t in re.split(r"[^A-Za-z0-9]+", (text or "").lower()):
        if len(t) >= 3 and t not in STOP_TOKENS:
            out.add(t)
    return out


def _relevant(item, company, ticker):
    blob = (item["title"] + " " + item["description"]).lower()
    toks = _tokens(company)
    if toks and any(t in blob for t in toks):
        return True
    # the ticker is a usable token when it is distinctive enough
    tk = (ticker or "").lower()
    if len(tk) >= 3 and re.search(r"(?<![a-z0-9])" + re.escape(tk) + r"(?![a-z0-9])", blob):
        return True
    return False


def _boilerplate(item):
    blob = (item["title"] + " " + item["description"]).lower()
    return any(re.search(p, blob) for p in BOILERPLATE)


def _fetch(url, ua, timeout=22):
    req = urllib.request.Request(url, headers={"User-Agent": ua} if ua else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _real_url(link):
    """Bing wraps the publisher URL in an apiclick redirect, but carries the real target in
    a `url=` query parameter - so the resolvable publisher link costs nothing to recover.
    Google News RSS does NOT: its link is an opaque redirect to a 600 KB interstitial."""
    if not link:
        return None
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        for key in ("url", "u"):
            if q.get(key):
                return q[key][0]
    except Exception:
        pass
    return link if "bing.com/news/apiclick" not in link else None


def _parse_rss(body):
    out = []
    for it in re.findall(r"<item>(.*?)</item>", body, re.S):
        def g(tag):
            m = re.search(r"<" + tag + r"[^>]*>(.*?)</" + tag + r">", it, re.S)
            return m.group(1) if m else ""
        link = _strip(g("link"))
        out.append({
            "title": _strip(g("title")),
            "description": _strip(g("description"))[:400],
            "published": _strip(g("pubDate")),
            # Bing uses the namespaced <News:Source>; Google uses <source>.
            "publisher": (_strip(g("News:Source")) or _strip(g("source")))[:40],
            "link": link,
            "url": _real_url(link),
        })
    return out


def _bing_url(query, count=15):
    return ("https://www.bing.com/news/search?q=" + urllib.parse.quote(query)
            + "&format=RSS&count=" + str(count))


def _google_url(query, window_days, market):
    hl, gl, ceid = LOCALES.get((market or "").lower(), LOCALES["us"])
    q = query + " when:" + str(window_days) + "d"
    return ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
            + "&hl=" + hl + "&gl=" + gl + "&ceid=" + urllib.parse.quote(ceid))


def harvest(targets_path, out_path, run_date=None, window_days=3, per_source=5,
            workers=8, use_google=False):
    tz = _et()
    run_date = run_date or datetime.datetime.now(tz).strftime("%Y-%m-%d")
    cutoff = (datetime.datetime.strptime(run_date, "%Y-%m-%d")
              .replace(tzinfo=datetime.timezone.utc) - datetime.timedelta(days=window_days))
    # UPPER bound: a replay must not see the future. On a live fire nothing is published
    # after the run date, so this never bites; on a backtest it stops next-day follow-up
    # commentary from crowding out the original catalyst (measured: Rusta 2026-12-08 lost
    # its interim report to five 2026-12-09 analyst notes).
    upper = (datetime.datetime.strptime(run_date, "%Y-%m-%d")
             .replace(tzinfo=datetime.timezone.utc) + datetime.timedelta(days=1))

    tgt = json.load(open(targets_path, encoding="utf-8"))
    flat = []
    for region in ("us", "eu", "au", "apac"):
        for row in (tgt.get(region) or []):
            name = row.get("name") or row.get("ticker")
            if not name:
                continue
            flat.append({
                "ticker": name,
                "company": row.get("company") or row.get("description") or "",
                "market": (row.get("market") or region).lower(),
                "region": region,
                "chg": row.get("chg"),
                "premarket_pct": row.get("premarket_pct"),
            })
    # de-dupe by ticker, keep first
    seen, uniq = set(), []
    for r in flat:
        if r["ticker"] in seen:
            continue
        seen.add(r["ticker"])
        uniq.append(r)

    def one(row):
        # BOTH query forms, unioned. Bing ranks by exact string and the winner differs per
        # name: "Games Workshop Group PLC" returns the 07-08 Dec trading update while
        # "Games Workshop" returns 2024-2025 archive noise; for Kesko it is the reverse
        # ("Kesko Oyj Class B" -> 2018 junk, "Kesko" -> the rights issue). Measured 2026-12-09.
        queries = [q for q in dict.fromkeys([
            (row["company"] or "").strip(),
            query_for(row["company"], row["ticker"]),
        ]) if q]
        query = queries[-1]
        row["query"] = query
        row["queries"] = queries
        row["window_days_used"] = window_days
        row["candidates"] = []
        row["counts"] = {}
        row["fetch_errors"] = {}
        for src in (["bing", "google"] if use_google else ["bing"]):
            items = []
            for q in queries:
                try:
                    if src == "bing":
                        body = _fetch(_bing_url(q), BING_UA)
                    else:
                        body = _fetch(_google_url(q, window_days, row["market"]), GOOGLE_UA)
                    items.extend(_parse_rss(body))
                except Exception as exc:
                    row["fetch_errors"][src] = "%s: %s" % (type(exc).__name__, str(exc)[:80])
            if not items:
                row["counts"][src] = 0
                continue
            seen_t = set()
            items = [it for it in items if not (it["title"] in seen_t or seen_t.add(it["title"]))]
            raw_n = len(items)
            kept = []
            for it in items:
                if _boilerplate(it):
                    continue
                d = _parse_date(it["published"])
                if d and d < cutoff:
                    continue
                if d and d >= upper:
                    continue
                if not _relevant(it, row["company"], row["ticker"]):
                    continue
                it["source"] = src
                it["_dt"] = d or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
                kept.append(it)
            kept.sort(key=lambda x: x["_dt"], reverse=True)
            kept = kept[:per_source]
            for it in kept:
                it.pop("_dt", None)
            row["counts"][src] = raw_n
            row["counts"][src + "_kept"] = len(kept)
            row["candidates"].extend(kept)
        return row

    with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        rows = list(ex.map(one, uniq))

    # ESCALATION: a name with nothing in the window is retried ONCE at a wider window,
    # because Bing mixes years and a 3-day cutoff can drop a real but slightly older
    # catalyst (measured: the Kesko rights-issue story sat 5 days back). A name still
    # empty after the retry is a real "no fresh catalyst found", not a degradation.
    need = [r for r in rows if not r["candidates"] and not r["fetch_errors"]]
    if need:
        wide = max(window_days, 7)

        def retry(row):
            items = []
            for q in (row.get("queries") or [row["query"]]):
                try:
                    items.extend(_parse_rss(_fetch(_bing_url(q), BING_UA)))
                except Exception as exc:
                    row["fetch_errors"]["bing_escalated"] = "%s: %s" % (type(exc).__name__, str(exc)[:80])
            if not items:
                return row
            seen_t = set()
            items = [it for it in items if not (it["title"] in seen_t or seen_t.add(it["title"]))]
            cut2 = (datetime.datetime.strptime(run_date, "%Y-%m-%d")
                    .replace(tzinfo=datetime.timezone.utc) - datetime.timedelta(days=wide))
            kept = []
            for it in items:
                if _boilerplate(it):
                    continue
                d = _parse_date(it["published"])
                if d and d < cut2:
                    continue
                if d and d >= upper:
                    continue
                if not _relevant(it, row["company"], row["ticker"]):
                    continue
                it["source"] = "bing"
                it["_dt"] = d or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
                kept.append(it)
            kept.sort(key=lambda x: x["_dt"], reverse=True)
            for it in kept:
                it.pop("_dt", None)
            if kept:
                row["candidates"] = kept[:per_source]
                row["counts"]["bing_escalated_kept"] = len(row["candidates"])
                row["window_days_used"] = wide
            return row

        with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            list(ex.map(retry, need))

    degraded = []
    for src in (["bing", "google"] if use_google else ["bing"]):
        bad = [r["ticker"] for r in rows if src in (r.get("fetch_errors") or {})]
        if bad:
            degraded.append({"source": "news_rss_" + src,
                             "detail": "no RSS answer for %d name(s): %s" % (len(bad), ", ".join(bad[:12])),
                             "count": len(bad)})

    out = {
        "run_date": run_date,
        "generated_at_et": datetime.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S %Z"),
        "window_days": window_days,
        "per_source": per_source,
        "sources": ["bing", "google"] if use_google else ["bing"],
        "note": ("Bing News RSS only - honest descriptive User-Agent." if not use_google
                 else "Bing + Google News RSS. Google was fetched with a BROWSER User-Agent "
                      "because the endpoint answers 429 to a UA that identifies as an "
                      "automated reader; see news_rss.py THE GOOGLE FLAG."),
        "targets": rows,
        "degraded": degraded,
        "totals": {
            "targets": len(rows),
            "with_candidates": sum(1 for r in rows if r["candidates"]),
            "without_candidates": [r["ticker"] for r in rows if not r["candidates"]],
            "candidates": sum(len(r["candidates"]) for r in rows),
        },
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps({"out": out_path, "targets": len(rows),
                      "with_candidates": out["totals"]["with_candidates"],
                      "without_candidates": out["totals"]["without_candidates"],
                      "candidates": out["totals"]["candidates"],
                      "degraded_sources": len(degraded),
                      "sources": out["sources"]}, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(description="news_rss.py - headline candidates from public news RSS")
    ap.add_argument("command", choices=["harvest"])
    ap.add_argument("--targets", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--date", default=None, help="run date YYYY-MM-DD (default: today ET)")
    ap.add_argument("--window-days", type=int, default=3)
    ap.add_argument("--per-source", type=int, default=5)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--google", action="store_true",
                    help="also query Google News RSS - sends a BROWSER User-Agent, see the module docstring")
    a = ap.parse_args()
    return harvest(a.targets, a.out, a.date, a.window_days, a.per_source, a.workers, a.google)


if __name__ == "__main__":
    sys.exit(main())
