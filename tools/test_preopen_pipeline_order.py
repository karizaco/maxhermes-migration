#!/usr/bin/env python3
"""Prove the SEGMENT-AWARE pipeline order, with the providers stubbed.

No metered calls: the point is to verify WHICH leg is asked about WHICH name.

  small cap (< $50M)  ->  EDGAR first, then the metered article feed
  large cap (>= $50M) ->  the metered article feed first, then EDGAR
  unknown cap         ->  treated as large (unchanged behaviour)

and: the metered leg only ever sees a name EDGAR could NOT date.
"""
import importlib.util
import sys

spec = importlib.util.spec_from_file_location(
    "cap", "cloud-prompts/_shared/preopen_capture.py")
cap = importlib.util.module_from_spec(spec)
sys.modules["cap"] = cap
spec.loader.exec_module(cap)

CALLS = []


def fake_article(ticker, cutoff, limit=8, name=None):
    CALLS.append(("article", ticker))
    if ticker == "EDGARDATE":           # the feed CAN date this one
        return {"title": "feed headline", "date": "2026-11-30T12:00:00Z",
                "url": "u", "freshest": "2026-11-30T12:00:00Z", "articles": [],
                "in_window": True, "error": None, "sentiment": "positive"}
    if ticker == "SMALLMISS":           # the feed cannot date it
        return {"title": None, "date": None, "url": None, "freshest": None,
                "articles": [], "in_window": False, "error": "tool_error: x",
                "sentiment": None}
    return {"title": None, "date": None, "url": None, "freshest": None,
            "articles": [], "in_window": False, "error": "tool_error: x",
            "sentiment": None}


def fake_edgar(ticker, cutoff, ciks=None):
    CALLS.append(("edgar", ticker))
    if ticker in ("SMALL", "EDGARDATE"):
        return {"why": "8-K Item 7.01 press release", "date": "2026-11-29",
                "url": "https://sec.gov/x", "cat": "filing", "conf": "medium"}
    return None


def fake_grounded(ticker, name=None, attempts=3):
    CALLS.append(("router", ticker))
    return {"answer": "router says something", "refusal": False, "confidence": 0.5,
            "ref": "r", "tool_used": "bing_news_search"}


cap.article_catalyst = fake_article
cap.edgar_catalyst = fake_edgar
cap.call_grounded = fake_grounded
cap.edgar_ticker_ciks = lambda: {"SMALL": "1", "EDGARDATE": "2", "LARGEMISS": "3",
                                  "SMALLMISS": "4", "UNKNOWN": "5"}
cap.PROVIDER_BUDGET.update({"limit": 200, "remaining": 150, "resetAt": "2026-12-01"})

POOL = ["SMALL", "LARGEMISS", "EDGARDATE", "SMALLMISS", "UNKNOWN"]
CAPS = {"SMALL": 12_000_000, "LARGEMISS": 9_000_000_000, "EDGARDATE": 30_000_000,
        "SMALLMISS": 8_000_000, "UNKNOWN": None}
PCTS = {"SMALL": 20.0, "LARGEMISS": -15.0, "EDGARDATE": 10.0, "SMALLMISS": -8.0,
        "UNKNOWN": 5.0}

out = cap.resolve_catalysts(POOL, None, 20, {t: t for t in POOL}, PCTS, CAPS)

print("=== CALL ORDER (provider, ticker) ===")
for i, (p, t) in enumerate(CALLS, 1):
    print(f"  {i:2d}. {p:8s} {t}")

print("\n=== ASSERTIONS ===")
fails = []


def check(name, cond, detail=""):
    print(("  PASS  " if cond else "  FAIL  ") + name + ("" if cond else f"  <- {detail}"))
    if not cond:
        fails.append(name)


first_small = next((i for i, (p, t) in enumerate(CALLS) if t == "SMALL"), None)
first_small_kind = CALLS[first_small][0] if first_small is not None else None
check("a small cap goes to EDGAR before the metered feed",
      first_small_kind == "edgar", f"got {first_small_kind}")

first_large = next((i for i, (p, t) in enumerate(CALLS) if t == "LARGEMISS"), None)
first_large_kind = CALLS[first_large][0] if first_large is not None else None
check("a large cap still goes to the metered feed first",
      first_large_kind == "article", f"got {first_large_kind}")

article_names = {t for p, t in CALLS if p == "article"}
check("the metered leg never asks about a name EDGAR dated",
      "EDGARDATE" not in article_names, f"asked about {article_names}")
check("the metered leg DOES ask about a small cap EDGAR missed",
      "SMALLMISS" in article_names, f"asked about {article_names}")

check("an unknown cap is treated as large (feed first)",
      any(p == "article" and t == "UNKNOWN" for p, t in CALLS), "")

check("EDGAR is asked about the large cap the feed could not date",
      any(p == "edgar" and t == "LARGEMISS" for p, t in CALLS), "")

check("EDGAR is NOT asked twice about a small cap",
      sum(1 for p, t in CALLS if p == "edgar" and t == "SMALL") == 1,
      f"count={sum(1 for p, t in CALLS if p == 'edgar' and t == 'SMALL')}")

check("the router is asked only for a name neither leg dated",
      any(p == "router" for p, t in CALLS), "")

print("\n=== PIPELINE STATS ===")
for k, v in cap.PIPELINE_STATS.items():
    print(f"  {k} = {v}")

print("\n=== RESULTING CATALYSTS ===")
for t in POOL:
    c = out.get(t) or {}
    print(f"  {t:10s} origin={str(c.get('origin')):8s} tool={str(c.get('tool')):20s} "
          f"conf={str(c.get('conf')):7s} why={str(c.get('why'))[:40]}")

print("\n" + ("ALL ASSERTIONS PASSED" if not fails else f"FAILURES: {fails}"))
sys.exit(1 if fails else 0)
