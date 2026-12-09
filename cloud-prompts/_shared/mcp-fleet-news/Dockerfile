# fleet-news MCP server - stdlib only, no pip installs.
# Deploy with the repo root directory set to cloud-prompts/_shared/mcp-fleet-news
FROM python:3.11-slim
WORKDIR /app
COPY news_rss.py fleet_news_mcp.py /app/
ENV PORT=8080
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python3", "fleet_news_mcp.py"]
