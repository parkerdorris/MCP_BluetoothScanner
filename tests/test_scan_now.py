"""Tests for the Bluetooth MCP server scan endpoint."""

from __future__ import annotations

from typing import List
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.ble import BLEScanner
from app.main import app, scanner as app_scanner
from app.schemas import ScanResult


@pytest.mark.asyncio
async def test_ble_scanner_produces_results(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure the BLE scanner transforms Bleak output into schema objects."""

    device = SimpleNamespace(
        address="AA:BB:CC:DD:EE:FF",
        name=None,
        metadata={"localName": "TestDevice"},
        rssi=None,
        details={"RSSI": -45},
    )
    advertisement = SimpleNamespace(
        service_uuids=["0000180f-0000-1000-8000-00805f9b34fb"],
        manufacturer_data={0x004C: b"\x01\x02"},
        local_name="AdvertisedName",
        rssi=-40,
    )

    class FakeScanner:
        def __init__(self, *args, **kwargs):
            self._callback = kwargs.get("detection_callback")
            if self._callback is None:
                raise AssertionError("detection_callback must be provided")
            self.started = False
            self.stopped = False

        async def start(self):
            self.started = True
            self._callback(device, advertisement)

        async def stop(self):
            self.stopped = True

    async def fake_sleep(duration: float):
        assert duration == pytest.approx(2.5)
        return None

    monkeypatch.setattr("app.ble.BleakScanner", FakeScanner)
    monkeypatch.setattr("app.ble.asyncio.sleep", fake_sleep)

    scanner = BLEScanner()
    results = await scanner.scan(timeout=2.5)

    assert len(results) == 1
    result = results[0]
    assert result.address == "AA:BB:CC:DD:EE:FF"
    assert result.name == "TestDevice"
    assert result.rssi == -40
    assert result.uuids == ["0000180f-0000-1000-8000-00805f9b34fb"]
    assert result.manufacturer_data == {"004c": "0102"}
    assert result.timestamp  # timestamp is auto-populated


def test_scan_now_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify the /tools/scan_now/invoke endpoint returns the expected JSON."""

    async def fake_scan(timeout: float) -> List[ScanResult]:
        assert timeout == pytest.approx(1.5)
        return [
            ScanResult(
                address="11:22:33:44:55:66",
                name=None,
                rssi=-60,
                uuids=[],
                manufacturer_data=None,
            )
        ]

    monkeypatch.setattr(app_scanner, "scan", fake_scan)

    client = TestClient(app)
    response = client.post(
        "/tools/scan_now/invoke",
        json={"timeout_sec": 1.5, "duplicates": True},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["devices"][0]["address"] == "11:22:33:44:55:66"
    assert "timestamp" in payload["devices"][0]
