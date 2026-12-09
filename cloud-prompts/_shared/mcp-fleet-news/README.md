# fleet-news - self-hosted MCP server for the headline harvest

Wraps `news_rss.py` as an MCP tool so the catalyst harvest is callable by any routine,
any agent or any model - not only by cron #15's bash step.

## Why a self-hosted MCP at all

`mcp_bridge.py` already speaks streamable-http JSON-RPC to any PUBLIC https MCP endpoint,
with no registration on agent.minimax.io. So a self-hosted server needs no platform support:
it only needs a public https URL. `resolve()` accepts a full URL for exactly this reason.

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `news_headlines` | `company` (required), `ticker`, `market`, `window_days`, `per_source` | candidates for one company |
| `news_harvest` | `targets` (array of `{ticker, company, market}`), `window_days`, `per_source` | candidates for many |

## Deploy (Railway)

1. New Project -> Deploy from GitHub repo -> `karizaco/maxhermes-migration`.
2. Set **Root Directory** to `cloud-prompts/_shared/mcp-fleet-news`.
3. Deploy. Railway builds the Dockerfile, terminates TLS and injects `$PORT`.
4. Copy the public URL, then call it from any routine:

```bash
printf '%s' '{"company":"Vestas Wind Systems","ticker":"VWS","window_days":5}' > /tmp/a.json
python3 /workspace/mcp_bridge.py https://YOUR-APP.up.railway.app/mcp news_headlines /tmp/a.json
```

No secrets are needed - the server only makes OUTBOUND requests to public news RSS.

## NOTE: news_rss.py here is a SYNCED COPY

The source of truth is `cloud-prompts/_shared/news_rss.py` (the one cron #15 fetches at run
time). This directory carries a copy because the container build context is this directory.
Re-copy it whenever the shared file changes:

```bash
cp ../news_rss.py ./news_rss.py && sha256sum news_rss.py ../news_rss.py   # must match
```
