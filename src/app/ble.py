"""BLE scanning utilities backed by Bleak."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bleak import BleakScanner
from .schemas import ScanResult


logger = logging.getLogger(__name__)


def _now_iso() -> str:
    """Return current UTC time as ISO 8601 string."""
    return datetime.now(timezone.utc).isoformat()


def _format_manufacturer_data(data: Dict[int, bytes]) -> Dict[str, str]:
    """Convert manufacturer data keys to hex and bytes to hex strings."""
    return {f"{key:04x}": value.hex() for key, value in data.items()}


def _result_from_ble(
    device: Any,
    adv: Optional[Any],
) -> ScanResult:
    """Transform Bleak discovery output into the API schema."""
    uuids: List[str] = []
    manufacturer_data: Optional[Dict[str, str]] = None

    platform_dicts: List[Dict[str, Any]] = []
    adv_data: Dict[str, Any] = {}

    if adv:
        service_uuids = getattr(adv, "service_uuids", None)
        if service_uuids:
            uuids = [uuid.lower() for uuid in service_uuids]

        manufacturer_raw = getattr(adv, "manufacturer_data", None)
        if manufacturer_raw:
            manufacturer_data = _format_manufacturer_data(manufacturer_raw)

        platform_data = getattr(adv, "platform_data", None)
        if isinstance(platform_data, dict):
            platform_dicts.append(platform_data)
        elif isinstance(platform_data, (list, tuple)):
            for item in platform_data:
                if isinstance(item, dict):
                    platform_dicts.append(item)

        data_payload = getattr(adv, "data", None)
        if isinstance(data_payload, dict):
            adv_data = data_payload

    address = getattr(device, "address", None)
    if address is None and isinstance(device, str):
        address = device
    if address is None and adv is not None:
        address = getattr(adv, "address", None)

    metadata = getattr(device, "metadata", None) or {}
    details = getattr(device, "details", None)

    name_candidates: List[Optional[str]] = [
        getattr(device, "name", None),
        metadata.get("localName"),
        metadata.get("LocalName"),
        metadata.get("name"),
    ]

    if isinstance(details, dict):
        name_candidates.extend(
            [
                details.get("kCBAdvDataLocalName"),
                details.get("localName"),
                details.get("Name"),
            ]
        )

    for platform_dict in platform_dicts:
        name_candidates.extend(
            [
                platform_dict.get("kCBAdvDataLocalName"),
                platform_dict.get("localName"),
                platform_dict.get("Name"),
            ]
        )

    name_candidates.extend(
        [
            getattr(adv, "local_name", None) if adv else None,
            getattr(adv, "localName", None) if adv else None,
            adv_data.get("local_name"),
            adv_data.get("LocalName"),
            adv_data.get("name"),
        ]
    )

    name = next((candidate for candidate in name_candidates if candidate), None)

    def normalize_rssi(value: Any) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return int(value)
        try:
            return int(str(value))
        except Exception:
            return None

    rssi_candidates: List[Optional[int]] = []

    if adv:
        rssi_candidates.append(normalize_rssi(getattr(adv, "rssi", None)))
        rssi_candidates.append(normalize_rssi(getattr(adv, "RSSI", None)))
        rssi_candidates.append(normalize_rssi(adv_data.get("rssi")))
        rssi_candidates.append(normalize_rssi(adv_data.get("RSSI")))

    rssi_candidates.append(normalize_rssi(getattr(device, "rssi", None)))

    if isinstance(details, dict):
        rssi_candidates.append(normalize_rssi(details.get("RSSI")))
        rssi_candidates.append(normalize_rssi(details.get("rssi")))

    if isinstance(metadata, dict):
        rssi_candidates.append(normalize_rssi(metadata.get("RSSI")))
        rssi_candidates.append(normalize_rssi(metadata.get("rssi")))

    for platform_dict in platform_dicts:
        rssi_candidates.append(normalize_rssi(platform_dict.get("RSSI")))
        rssi_candidates.append(normalize_rssi(platform_dict.get("rssi")))

    rssi = next((candidate for candidate in rssi_candidates if candidate is not None), None)

    if address is None:
        logger.warning("Encountered BLE device without an address; substituting 'unknown'.")
    if not name:
        logger.debug("BLE device %s missing name; advertisement data may not include local name.", address)

    return ScanResult(
        address=address or "unknown",
        name=name or metadata.get("localName"),
        rssi=rssi,
        uuids=uuids,
        manufacturer_data=manufacturer_data,
        timestamp=_now_iso(),
    )


@dataclass
class BLEScanner:
    """Coordinates BLE scans ensuring only one runs at a time."""

    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def scan(self, timeout: float) -> List[ScanResult]:
        """Run a single BLE scan and return the discovered devices."""
        logger.info("Starting BLE scan with timeout=%s", timeout)
        async with self._lock:
            results: Dict[str, ScanResult] = {}
            seen_counter = 0

            def detection_callback(device: Any, adv: Any) -> None:
                result = _result_from_ble(device, adv)
                key = result.address
                nonlocal seen_counter
                if key == "unknown":
                    seen_counter += 1
                    key = f"unknown-{seen_counter}"
                results[key] = result
                logger.debug(
                    "Detected BLE device address=%s name=%s rssi=%s",
                    result.address,
                    result.name,
                    result.rssi,
                )

            scanner = BleakScanner(detection_callback=detection_callback)
            try:
                await scanner.start()
                await asyncio.sleep(timeout)
            except Exception:
                logger.exception("Bleak scanner failed during scan")
                raise
            finally:
                try:
                    await scanner.stop()
                except Exception:
                    logger.exception("Failed to stop Bleak scanner cleanly")

        logger.info("BLE scan completed with %d device(s)", len(results))
        return list(results.values())
