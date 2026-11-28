"""Vercel entrypoint: the Leopards Courier MCP server, served over HTTP.

Vercel's Python runtime looks for a FastAPI instance named `app`, so the
FastMCP ASGI app is mounted inside one. The MCP endpoint is `/mcp`.

This deployment is bring-your-own-credentials: it holds no Leopards API key
of its own. Each caller sends their own key and password per request, and
they are forwarded to Leopards unchanged.
"""

from __future__ import annotations

from fastapi import FastAPI

from leopards import config
from leopards.server import mcp

# Stateless + JSON responses: each Vercel invocation is a fresh process, so
# there is nowhere to keep an SSE session between requests.
mcp_app = mcp.http_app(path="/mcp", stateless_http=True, json_response=True)

app = FastAPI(
    title="Leopards Courier MCP Server",
    description="Leopards Courier eCom merchant API exposed over the Model Context Protocol.",
    version="1.0.0",
    lifespan=mcp_app.lifespan,
)


@app.get("/")
async def root() -> dict:
    """Human-readable landing page for the deployment."""
    return {
        "name": "Leopards Courier MCP Server",
        "mcp_endpoint": "/mcp",
        "transport": "streamable-http",
        "leopards_api": config.BASE_URL,
        "authentication": {
            "model": "bring-your-own-credentials",
            "detail": (
                "Send your own Leopards API key and password on each request; "
                "this server stores none. They are forwarded to Leopards "
                "unchanged and are never retained or logged."
            ),
            "accepted": [
                "Authorization: Bearer <api_key>:<api_password>",
                "x-api-key: <api_key> + x-api-password: <api_password>",
                "?api_key=<api_key>&api_password=<api_password>",
            ],
            "get_credentials": "Leopards merchant portal -> API Settings -> API Management",
        },
        "tools": sorted(t.name for t in await mcp.list_tools()),
        "shared_fallback_credentials_configured": bool(
            config.DEFAULT_API_KEY and config.DEFAULT_API_PASSWORD
        ),
    }


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


# Mounted last so the routes above still resolve.
app.mount("/", mcp_app)
