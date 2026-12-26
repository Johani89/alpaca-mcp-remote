"""Dedicated ASGI entrypoint for the remote Alpaca MCP server deployment.

Railway should import this module with:
    uvicorn alpaca_mcp_server.app:app --host 0.0.0.0 --port ${PORT:-8080}

The rule engine has its own ASGI app at alpaca_rule_engine.control:app and is
intentionally not imported here. This module serves only the MCP deployment.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import __version__
from . import browser_tools  # noqa: F401 - registers the browser tools
from .server import AuthHeaderMiddleware, mcp


# Beside the source tree in a checkout, or in the working directory once pip-installed.
MANIFEST_PATHS = [root / ".well-known" / "mcp" / "manifest.json"
                  for root in (Path(__file__).resolve().parents[2], Path.cwd())]
MCP_PATH = "/mcp"


def _load_manifest() -> dict[str, Any]:
    """Load the MCP manifest shipped with the repository."""
    path = next(p for p in MANIFEST_PATHS if p.exists())
    return json.loads(path.read_text(encoding="utf-8"))


@mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
async def health(_: Request) -> Response:
    """Railway health check for the MCP service, not the rule engine."""
    return JSONResponse(
        {
            "status": "ok",
            "service": "alpaca-mcp-server",
            "version": __version__,
            "transport": MCP_PATH,
        }
    )


@mcp.custom_route("/health/", methods=["GET"], include_in_schema=False)
async def health_slash(_: Request) -> Response:
    """Slash-compatible Railway health check."""
    return await health(_)


@mcp.custom_route("/.well-known/mcp/manifest.json", methods=["GET"], include_in_schema=False)
async def manifest(_: Request) -> Response:
    """Return the MCP manifest JSON for discovery."""
    return JSONResponse(_load_manifest())


@mcp.custom_route("/.well-known/mcp", methods=["GET"], include_in_schema=False)
async def manifest_alias(_: Request) -> Response:
    """Compatibility alias for clients that probe /.well-known/mcp."""
    return JSONResponse(_load_manifest())


# FastMCP 1.21 configures the transport path through settings.
# Network binding is owned by Uvicorn, not streamable_http_app().
mcp.settings.streamable_http_path = MCP_PATH

# custom_route endpoints and /mcp are included in this Starlette application.
app = AuthHeaderMiddleware(mcp.streamable_http_app())
