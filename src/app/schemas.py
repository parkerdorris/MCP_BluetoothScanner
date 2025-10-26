"""Pydantic schemas for the Bluetooth MCP server API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, ConfigDict, validator


def utc_isoformat() -> str:
    """Return the current UTC timestamp in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat()


class ScanRequest(BaseModel):
    """Input payload for the scan_now tool."""

    timeout_sec: float = Field(
        5.0,
        gt=0,
        description="Duration of the BLE scan in seconds.",
    )
    duplicates: bool = Field(
        False,
        description=(
            "Ignored flag retained for API compatibility. "
            "The proof-of-concept always collapses duplicates."
        ),
    )


class ScanResult(BaseModel):
    """Representation of a discovered BLE device."""

    address: str = Field(..., description="Device MAC address or UUID.")
    name: Optional[str] = Field(
        None,
        description="Device name if advertised.",
    )
    rssi: Optional[int] = Field(
        None,
        description="Received Signal Strength Indicator in dBm.",
    )
    uuids: List[str] = Field(
        default_factory=list,
        description="Advertised service UUIDs.",
    )
    manufacturer_data: Optional[Dict[str, str]] = Field(
        None,
        description="Manufacturer specific data encoded as hex strings.",
    )
    timestamp: str = Field(
        default_factory=utc_isoformat,
        description="Timestamp when the device was recorded (UTC ISO 8601).",
    )

    @validator("uuids", pre=True, each_item=True)
    def normalize_uuid(cls, value: str) -> str:
        """Ensure UUIDs are lower-case strings."""
        if value is None:
            return value
        return str(value).lower()


class ScanResponse(BaseModel):
    """Response payload for the scan_now tool."""

    devices: List[ScanResult] = Field(
        default_factory=list,
        description="Discovered BLE devices.",
    )


class ToolMetadata(BaseModel):
    """Metadata describing an MCP tool."""

    name: str
    description: str
    input_schema: Dict[str, object] = Field(alias="inputSchema")

    model_config = ConfigDict(populate_by_name=True, alias_generator=None)


class ToolsResponse(BaseModel):
    """Response wrapper for listing available tools."""

    tools: List[ToolMetadata]
