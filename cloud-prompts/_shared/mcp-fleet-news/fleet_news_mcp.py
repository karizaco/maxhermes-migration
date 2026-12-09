#!/usr/bin/env python3
"""
fleet_news_mcp.py - a self-hosted MCP server exposing the news_rss headline harvest.

WHY THIS EXISTS
--------------
The fleet reaches MCP servers from the cron sandbox over plain JSON-RPC (see mcp_bridge.py),
with no registration on agent.minimax.io. That works for any PUBLIC https streamable-http
MCP endpoint. This file is such a server: it wraps news_rss.py so the headline harvest is a
callable tool for any routine, any agent or any model - not just cron #15's bash step.

PROTOCOL (matches what mcp_bridge.py sends and reads)
  POST <base>/mcp   Content-Type: application/json
                     Accept: application/json, text/event-stream
  methods: initialize, tools/list, tools/call
  response: plain JSON, or SSE framing with `data: {...}` lines
  result shape for tools/call: {"content": [{"type": "text", "text": "<json>"}]}

TOOLS
  news_headlines  {company, ticker?, window_days?, per_source?, market?}
                  -> {query, window_days_used, candidates[], counts{}, fetch_errors{}}
  news_harvest    {targets: [{ticker, company, market?}], window_days?, per_source?}
                  -> the full news_rss.harvest() output

DEPLOY (Railway / any container host) - see Dockerfile + railway.json beside this file.
  The host must terminate TLS and forward to $PORT. No secrets are needed: the server only
  makes OUTBOUND requests to public news RSS.

RUN LOCALLY
  PORT=8765 python3 fleet_news_mcp.py
  curl -sS -X POST http://127.0.0.1:8765/mcp -H "Content-Type: application/json" \
       -H "Accept: application/json, text/event-stream" \
       -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
"""

import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import news_rss as nr

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "news_headlines",
        "description": ("Dated news headlines for ONE company, from public news RSS (Bing). "
                        "Query on the COMPANY NAME, never a bare ticker - a ticker returns "
                        "the wrong company. Returns title, description, publisher, link, "
                        "published date, newest first."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "company": {"type": "string", "description": "Company name, e.g. 'Vestas Wind Systems'"},
                "ticker": {"type": "string", "description": "Optional ticker, used as a fallback relevance token"},
                "market": {"type": "string", "description": "Optional market key for the locale, e.g. denmark"},
                "window_days": {"type": "integer", "default": 3},
                "per_source": {"type": "integer", "default": 5},
            },
            "required": ["company"],
        },
    },
    {
        "name": "news_harvest",
        "description": ("Dated news headlines for MANY companies in one call, from public news "
                        "RSS (Bing). Accepts the shape of the pipeline's catalyst-targets "
                        "entries: [{ticker, company, market}]."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "targets": {"type": "array", "items": {"type": "object"}},
                "window_days": {"type": "integer", "default": 3},
                "per_source": {"type": "integer", "default": 5},
            },
            "required": ["targets"],
        },
    },
]


def _one(company, ticker, market, window_days, per_source):
    """One company through the same code path the harvest uses."""
    import datetime
    run_date = datetime.datetime.now(nr._et()).strftime("%Y-%m-%d")
    queries = [q for q in dict.fromkeys([
        (company or "").strip(),
        nr.query_for(company, ticker),
    ]) if q]
    cutoff = (datetime.datetime.strptime(run_date, "%Y-%m-%d")
              .replace(tzinfo=datetime.timezone.utc) - datetime.timedelta(days=window_days))
    items, errors = [], {}
    for q in queries:
        try:
            items.extend(nr._parse_rss(nr._fetch(nr._bing_url(q), nr.BING_UA)))
        except Exception as exc:
            errors["bing"] = "%s: %s" % (type(exc).__name__, str(exc)[:80])
    seen, uniq = set(), []
    for it in items:
        if it["title"] in seen:
            continue
        seen.add(it["title"])
        uniq.append(it)
    kept = []
    for it in uniq:
        if nr._boilerplate(it):
            continue
        d = nr._parse_date(it["published"])
        if d and d < cutoff:
            continue
        if not nr._relevant(it, company, ticker):
            continue
        it["source"] = "bing"
        it["_dt"] = d or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
        kept.append(it)
    kept.sort(key=lambda x: x["_dt"], reverse=True)
    for it in kept:
        it.pop("_dt", None)
    return {
        "ticker": ticker,
        "company": company,
        "market": market,
        "queries": queries,
        "window_days_used": window_days,
        "raw_items": len(uniq),
        "candidates": kept[:per_source],
        "fetch_errors": errors,
    }


def call_tool(name, args):
    if name == "news_headlines":
        return _one(args.get("company"), args.get("ticker"), args.get("market"),
                    int(args.get("window_days", 3)), int(args.get("per_source", 5)))
    if name == "news_harvest":
        import tempfile
        rows = args.get("targets") or []
        wd = int(args.get("window_days", 3))
        ps = int(args.get("per_source", 5))
        out = []
        for r in rows:
            out.append(_one(r.get("company") or r.get("name") or r.get("ticker"),
                            r.get("ticker") or r.get("name"), r.get("market"), wd, ps))
        return {"targets": out,
                "totals": {"targets": len(out),
                           "with_candidates": sum(1 for x in out if x["candidates"]),
                           "candidates": sum(len(x["candidates"]) for x in out)}}
    raise KeyError("unknown tool: %s" % name)


def handle(req):
    method = req.get("method")
    rid = req.get("id")
    try:
        if method == "initialize":
            result = {"protocolVersion": PROTOCOL_VERSION,
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "fleet-news", "version": "1.0.0"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            p = req.get("params") or {}
            data = call_tool(p.get("name"), p.get("arguments") or {})
            result = {"content": [{"type": "text",
                                   "text": json.dumps(data, ensure_ascii=False)}]}
        elif method in ("notifications/initialized", "ping"):
            return {"jsonrpc": "2.0", "id": rid, "result": {}}
        else:
            return {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32601, "message": "method not found: %s" % method}}
        return {"jsonrpc": "2.0", "id": rid, "result": result}
    except Exception as exc:
        return {"jsonrpc": "2.0", "id": rid,
                "result": {"content": [{"type": "text",
                                        "text": json.dumps({"error": str(exc),
                                                            "trace": traceback.format_exc()[-400:]})}],
                           "isError": True}}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/") in ("", "/health", "/mcp"):
            self._send({"ok": True, "server": "fleet-news", "tools": [t["name"] for t in TOOLS]})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            req = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            self._send({"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "parse error: %s" % exc}}, 400)
            return
        self._send(handle(req))

    def log_message(self, fmt, *a):
        sys.stderr.write("[fleet-news] " + (fmt % a) + "\n")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    sys.stderr.write("[fleet-news] listening on 0.0.0.0:%d\n" % port)
    srv.serve_forever()
