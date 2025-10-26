# PRD: Bluetooth MCP Server (Proof of Concept)

## Overview
This document defines a **Model Context Protocol (MCP)** server that exposes local **Bluetooth Low Energy (BLE)** scanning functionality on macOS.  
The goal is to let **ChatGPT (via a Developer Mode Connector)** discover and call this server to **scan for nearby BLE devices** and return their names, addresses, and RSSI values.

This is a **proof of concept**, not a production service. It prioritizes clarity and simplicity.

---

## Objectives
- Allow ChatGPT (or any MCP-compatible client) to issue a `scan_now` command.
- The server performs a single BLE scan on the Mac host.
- Return discovered devices as JSON, including:
  - Device address (MAC or UUID)
  - Name (if available)
  - RSSI (signal strength)
  - Optional advertised service UUIDs or manufacturer data

---

## Tech Stack
| Component | Choice | Notes |
|------------|---------|-------|
| Language | **Python 3.10+** | Widely supported; integrates easily with MCP SDK. |
| Framework | **FastAPI** | Minimal boilerplate, easy OpenAPI schema generation. |
| BLE Access | **Bleak** | Cross-platform Python library that wraps CoreBluetooth. |
| MCP Layer | **OpenAI MCP Python SDK** | Provides registration of tools and JSON schema. |
| Runtime | Local (Mac Mini) | Exposed to ChatGPT via Cloudflare Tunnel or ngrok. |

---

## Functional Requirements

### 1. Tool: `scan_now`
- **Description:** Perform a one-shot BLE scan for a configurable duration.
- **Input (JSON):**
  ```json
  {
    "timeout_sec": 5,
    "duplicates": false
  }
  ```
- **Output (JSON):**
  ```json
  {
    "devices": [
      {
        "address": "XX:XX:XX:XX:XX:XX",
        "name": "DeviceName",
        "rssi": -60,
        "uuids": ["0000180f-0000-1000-8000-00805f9b34fb"],
        "timestamp": "2025-10-25T14:05:00Z"
      }
    ]
  }
  ```

### 2. Server Behavior
- When ChatGPT calls `/tools/scan_now/invoke`, the server:
  1. Starts Bleak’s discovery process for `timeout_sec` seconds.
  2. Collects results and serializes them to JSON.
  3. Returns immediately with the response body above.

### 3. Tool Metadata
- The server must expose tool metadata so ChatGPT knows what methods are available:
  ```json
  {
    "tools": [
      {
        "name": "scan_now",
        "description": "Perform a one-shot Bluetooth LE scan and return discovered devices",
        "input_schema": { "type": "object", "properties": { "timeout_sec": {"type":"number"} } }
      }
    ]
  }
  ```

### 4. API Transport
- MCP communication is standard **HTTP POST + JSON**.  
- The POC will use plain HTTP on localhost for development.  
- When connecting from ChatGPT Developer Mode, use an HTTPS tunnel such as ngrok.

### 5. Permissions / macOS Privacy
- macOS will prompt for Bluetooth permission the first time Bleak is used.  
- The permission will apply to the running interpreter (e.g., `python3`).
- No Info.plist is required for local CLI use.

---

## Non-Functional Requirements
| Aspect | Decision |
|--------|-----------|
| **Auth** | None for local POC. |
| **Persistence** | None — results live only in memory per request. |
| **Concurrency** | Single-scan at a time; reject new requests while scanning. |
| **Error Handling** | Return 500 with JSON message if BLE stack fails. |
| **Logging** | Print to stdout only. |

---

## Example Endpoints (for local testing)

| Method | Path | Description |
|---------|------|-------------|
| `GET` | `/health` | Returns `"ok"` |
| `POST` | `/tools/scan_now/invoke` | Runs BLE scan |

Example request:
```bash
curl -X POST http://127.0.0.1:8080/tools/scan_now/invoke   -H "Content-Type: application/json"   -d '{"timeout_sec":5}'
```

---

## Expected MCP Connector Setup (in ChatGPT Developer Mode)
| Field | Example Value |
|--------|----------------|
| **Name** | `Mac Bluetooth Scanner` |
| **Base URL** | `https://<your-tunnel-url>.ngrok.io/` |
| **Auth Header** | none (for local) |
| **Tools** | Auto-discovered from server |

Once connected, you can prompt:
> “Use the Mac Bluetooth Scanner connector to scan nearby devices for 5 seconds and list their names and RSSI.”

---

## Implementation Notes

### Code Skeleton
```python
from fastapi import FastAPI
from pydantic import BaseModel
import asyncio
from bleak import BleakScanner

app = FastAPI()

class ScanRequest(BaseModel):
    timeout_sec: float = 5.0
    duplicates: bool = False

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/tools/scan_now/invoke")
def scan_now(req: ScanRequest):
    async def do_scan():
        devices = await BleakScanner.discover(timeout=req.timeout_sec)
        return [{
            "address": d.address,
            "name": d.name,
            "rssi": d.rssi,
            "uuids": d.metadata.get("uuids", []),
            "timestamp": "TODO:add_ISO_time"
        } for d in devices]

    results = asyncio.run(do_scan())
    return {"devices": results}
```

### Running Locally
```bash
pip install fastapi uvicorn bleak
uvicorn server:app --host 127.0.0.1 --port 8080
```

### Tunneling to HTTPS
```bash
ngrok http 8080
# copy the HTTPS URL into ChatGPT connector settings
```

---

## Common Questions (and Answers Codex might ask)

**Q: Does Bleak require root privileges?**  
A: No. Standard user is fine; it uses CoreBluetooth.

**Q: What happens if no devices are found?**  
A: Return `{ "devices": [] }`.

**Q: How should timeouts be handled?**  
A: Bleak handles internally; just await `discover(timeout)`.

**Q: Should results include duplicates?**  
A: For simplicity, Bleak filters duplicates by default; the `duplicates` flag is ignored for POC.

**Q: How is this MCP-compatible?**  
A: Each tool endpoint follows the MCP spec: `/tools/{name}/invoke` POST with JSON input/output schemas.  
   ChatGPT Developer Mode automatically reads the `/tools` list and exposes them.

**Q: How can I test without ChatGPT?**  
A: Use `curl` or `httpie` to POST to `/tools/scan_now/invoke` and inspect JSON output.

**Q: Do I need an Apple Developer License?**  
A: No. macOS local apps may access Bluetooth with user permission.

**Q: How do I extend this later?**  
A: Add `/tools/start_scan`, `/tools/stop_scan`, or a websocket endpoint for continuous discovery.

---

## Future Enhancements (out of scope for POC)
- Authentication (Bearer token)
- Streaming events (SSE/WebSocket)
- Device connection & GATT reads
- Packaging as a signed `.app`
- Cross-platform Linux/Windows support

---

## Acceptance Criteria
- ✅ `uvicorn server:app` runs without errors on macOS 12+  
- ✅ `POST /tools/scan_now/invoke` returns valid JSON within 10 seconds  
- ✅ ChatGPT connector can call the tool and receive a JSON array of discovered devices  
- ✅ Clear documentation for setup and usage

---

*End of Document*
