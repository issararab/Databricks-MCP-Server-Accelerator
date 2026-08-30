"""
FastAPI application configuration for the MCP server.

This module sets up the core application by:
1. Creating and configuring the FastMCP server instance
2. Loading and registering all MCP tools
3. Capturing request headers for user authentication (middleware)
4. Combining MCP routes with standard FastAPI routes
5. Optionally serving static files for a web frontend
6. Booting the optional Slack bot via a side-effect import

The MCP (Model Context Protocol) server provides tools that can be called by
AI assistants and other clients. FastMCP makes it easy to expose these tools
over HTTP using the MCP protocol standard.
"""

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastmcp import FastMCP
from starlette.applications import Starlette

# Imported for its side effect: starts the Slack bot (if configured).
import server.slack_socket  # noqa: F401

from .tools import load_tools
from .utils import header_store

mcp_server: FastMCP = FastMCP(name="custom-mcp-server")

STATIC_DIR: Path = Path(__file__).parent / "../static"

# Load and register all tools with the MCP server
# Tools are defined in server/tools.py
load_tools(mcp_server)

# Convert the MCP server to a streamable HTTP application
# This creates an ASGI app that implements the MCP protocol over HTTP
mcp_app: Starlette = mcp_server.http_app(stateless_http=True)

# ============================================================================
# FastAPI Application Setup
# ============================================================================

# Create a separate FastAPI instance for additional API endpoints
# This allows you to add custom routes alongside the MCP endpoints
app: FastAPI = FastAPI(
    title="Custom MCP Server",
    description="Custom MCP Server for the app",
    version="0.1.0",
    lifespan=mcp_app.lifespan,  # Share the lifespan context with MCP app
)


# response_model=None: FastAPI cannot derive a Pydantic model from the
# FileResponse part of the return annotation.
@app.get("/", include_in_schema=False, response_model=None)
async def serve_index() -> FileResponse | dict[str, str]:
    """Serve the static landing page, or a JSON notice when it is absent."""
    if STATIC_DIR.exists() and (STATIC_DIR / "index.html").exists():
        return FileResponse(STATIC_DIR / "index.html")
    else:
        return {"message": "Custom MCP Server is running", "status": "healthy"}


# Create the final application by combining MCP routes with custom API routes
# This is the application that uvicorn will serve
combined_app: FastAPI = FastAPI(
    title="Combined MCP App",
    routes=[
        *mcp_app.routes,  # MCP protocol routes (tools, resources, etc.)
        *app.routes,  # Your custom API routes (if any)
    ],
    lifespan=mcp_app.lifespan,  # Use MCP's lifespan for proper startup/shutdown
)

# Export the combined_app for uvicorn to import
# Usage: uvicorn server.app:combined_app


# Adds middleware to capture the user token from the request headers
@combined_app.middleware("http")
async def capture_headers(request: Request, call_next):
    """Middleware to capture request headers for authentication"""
    header_store.set(dict(request.headers))
    return await call_next(request)


# ============================================================================
# Slack Events webhook (user triggers agent from Slack)
# ============================================================================


@combined_app.post("/slack/events")
async def slack_events(request: Request) -> dict[str, Any]:
    """Answer Slack's URL-verification challenge (Events API endpoint stub)."""
    payload = await request.json()

    # Slack URL verification challenge: must respond immediately
    if payload.get("type") == "url_verification":
        return {"challenge": payload["challenge"]}

    return {"ok": True}
