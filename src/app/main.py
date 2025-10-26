"""Application entrypoint for the Bluetooth MCP server."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request

from .ble import BLEScanner
from .routes import create_router

app = FastAPI(
    title="Bluetooth MCP Server",
    version="0.1.0",
    description="Proof-of-concept MCP server exposing a BLE scan tool.",
)

logging.basicConfig(level=logging.INFO)

scanner = BLEScanner()
app.include_router(create_router(scanner))


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log inbound HTTP requests and outbound status codes."""
    body_bytes = await request.body()
    body_preview = body_bytes.decode("utf-8", errors="replace")[:500] if body_bytes else ""
    logging.info(
        "Incoming request method=%s path=%s query=%s body=%s",
        request.method,
        request.url.path,
        request.url.query,
        body_preview,
    )

    response = await call_next(request)

    logging.info(
        "Completed request method=%s path=%s status=%s",
        request.method,
        request.url.path,
        response.status_code,
    )
    return response


@app.on_event("shutdown")
async def shutdown_event() -> None:
    """Ensure pending scan tasks are cancelled on shutdown."""
    # No explicit shutdown steps yet; reserved for future extension.
    return None
