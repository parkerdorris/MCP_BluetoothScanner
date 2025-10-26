"""FastAPI routes for the Bluetooth MCP server."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from bleak.exc import BleakError

from .ble import BLEScanner
from .schemas import ScanRequest, ScanResponse, ToolMetadata, ToolsResponse


logger = logging.getLogger(__name__)


def create_router(scanner: BLEScanner) -> APIRouter:
    """Create an APIRouter wired up to the BLE scanner."""
    router = APIRouter()

    tool_metadata = ToolMetadata(
        name="scan_now",
        description="Perform a one-shot Bluetooth LE scan and return discovered devices.",
        input_schema=ScanRequest.model_json_schema(),
    )

    @router.get("/health")
    async def health() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @router.get("/")
    async def root() -> JSONResponse:
        payload = ToolsResponse(tools=[tool_metadata]).model_dump(by_alias=True)
        return JSONResponse(payload)

    @router.post("/")
    async def mcp_entrypoint(request: Request) -> JSONResponse:
        payload = await request.json()
        method = payload.get("method")
        rpc_id = payload.get("id")
        logger.info("Received MCP request method=%s id=%s payload=%s", method, rpc_id, payload)

        def rpc_response(result: dict) -> JSONResponse:
            response_payload = {"jsonrpc": "2.0", "id": rpc_id, "result": result}
            logger.info("Responding to method=%s id=%s payload=%s", method, rpc_id, response_payload)
            return JSONResponse(response_payload)

        if method == "initialize":
            params = payload.get("params", {}) or {}
            protocol_version = params.get("protocolVersion") or "2025-06-18"
            result = {
                "protocolVersion": protocol_version,
                "serverInfo": {
                    "name": "bluetooth-mcp-server",
                    "version": "0.1.0",
                },
                "capabilities": {
                    "tools": {
                        "list": True,
                        "call": True,
                    }
                },
            }
            return rpc_response(result)

        if method in ("tools/list", "tools.list"):
            result = {
                "tools": [tool_metadata.model_dump(by_alias=True)],
            }
            return rpc_response(result)

        if method in ("tools/call", "tools.call"):
            params = payload.get("params") or {}
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            if tool_name != tool_metadata.name:
                error = {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {
                        "code": -32601,
                        "message": f"Unknown tool: {tool_name}",
                    },
                }
                return JSONResponse(error, status_code=400)

            request_model = ScanRequest(**arguments)
            try:
                devices = await scanner.scan(timeout=request_model.timeout_sec)
            except BleakError as exc:
                logger.exception("BLE-specific error during tools.call")
                error_response = {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {
                        "code": -32000,
                        "message": f"BLE scan failed: {exc}",
                    },
                }
                return JSONResponse(error_response, status_code=500)
            except Exception as exc:
                logger.exception("Unexpected error during tools.call")
                error_response = {
                    "jsonrpc": "2.0",
                    "id": rpc_id,
                    "error": {
                        "code": -32001,
                        "message": f"Unexpected error: {exc}",
                    },
                }
                return JSONResponse(error_response, status_code=500)

            serialized_devices = ScanResponse(devices=devices).model_dump()
            summary_text = (
                f"Discovered {len(serialized_devices['devices'])} BLE device(s). "
                "Full results attached as JSON."
            )
            import json
            formatted = json.dumps(serialized_devices, indent=2)
            result = {
                "content": [
                    {
                        "type": "text",
                        "text": f"{summary_text}\n\n```json\n{formatted}\n```",
                    },
                ],
                "isError": False,
            }
            return rpc_response(result)

        if method == "notifications/initialized":
            # Acknowledge notifications explicitly
            return rpc_response({})

        # For notifications or unsupported methods, acknowledge with empty result
        logger.warning("Received unsupported MCP method: %s", method)
        return rpc_response({})

    @router.get("/tools")
    async def list_tools() -> JSONResponse:
        payload = ToolsResponse(tools=[tool_metadata]).model_dump(by_alias=True)
        return JSONResponse(payload)

    @router.post("/tools")
    async def list_tools_post() -> JSONResponse:
        payload = ToolsResponse(tools=[tool_metadata]).model_dump(by_alias=True)
        return JSONResponse(payload)

    @router.post("/tools/scan_now/invoke", response_model=ScanResponse)
    async def scan_now(request: ScanRequest) -> ScanResponse:
        logger.info(
            "Received scan_now request: timeout_sec=%s, duplicates=%s",
            request.timeout_sec,
            request.duplicates,
        )
        try:
            devices = await scanner.scan(timeout=request.timeout_sec)
        except BleakError as exc:
            logger.exception("BLE-specific error during scan")
            raise HTTPException(status_code=500, detail=f"BLE scan failed: {exc}") from exc
        except Exception as exc:  # pragma: no cover - guard unexpected runtime failures
            logger.exception("Unexpected error during BLE scan")
            raise HTTPException(status_code=500, detail="Unexpected error during BLE scan.") from exc

        return ScanResponse(devices=devices)

    return router
