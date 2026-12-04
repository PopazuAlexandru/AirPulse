# AirPulse

AirPulse combines an ESP32 indoor-air monitor with an authenticated FastAPI
ingestion service, Prometheus metrics, and a provisioned Grafana dashboard.

## Architecture

```mermaid
flowchart LR
    S["ESP32 sensors"] -->|"POST /telemetry (Bearer token)"| A["FastAPI AI service"]
    A -->|"/metrics scrape"| P["Prometheus"]
    P -->|"PromQL queries"| G["Grafana"]
```

All containers join the dedicated Compose bridge network `airpulse`. Only the
API is published on all host interfaces so the ESP32 can reach it; Prometheus
and Grafana are bound to localhost for local administration. Prometheus needs
no application secret. The API token and Grafana login are read from `.env`.

## Docker services

| Compose service | Host port | Container port | Role |
|---|---:|---:|---|
| `ai-service` | `8000` (all host interfaces) | `8000` | FastAPI telemetry ingestion, anomaly scoring, health, and Prometheus metrics |
| `prometheus` | `127.0.0.1:9090` | `9090` | Scrapes the AI service every 3 seconds, stores time series, and evaluates alert rules |
| `grafana` | `127.0.0.1:3000` | `3000` | Serves the provisioned AirPulse dashboard using Prometheus as its data source |

Each service has `restart: unless-stopped` and a healthcheck. Compose waits for
the AI service and Prometheus to become healthy before starting their dependent
services. Prometheus data and Grafana data persist in named Docker volumes.

## Configure secrets and start the stack

Run these commands from the repository root in PowerShell. `.env` is ignored by
Git. Create it from the template once, replace the token and password
placeholders with private values, and keep the API token the same as the ESP32
`api_token`.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
# Set API_TOKEN, GF_SECURITY_ADMIN_USER, and GF_SECURITY_ADMIN_PASSWORD.
docker compose config
docker compose up -d --build
docker compose ps
```

To generate strong local credentials, run this and copy its output into `.env`:

```powershell
py -c "import secrets; print('API_TOKEN=airpulse_' + secrets.token_urlsafe(32)); print('GF_SECURITY_ADMIN_USER=admin'); print('GF_SECURITY_ADMIN_PASSWORD=' + secrets.token_urlsafe(24))"
```

The model baseline is trained during the AI image build. Keep `.env` private;
do not commit it or use local development credentials in a deployed system.

## API reference

### `POST /telemetry`

Accepts one JSON telemetry sample. A successful response includes the smoothed
anomaly score, anomaly flag, and status reason.

**Headers**

| Header | Requirement |
|---|---|
| `Authorization` | Required: `Bearer <API_TOKEN>` |
| `Content-Type` | Required: `application/json` |

**JSON request schema**

All fields are required. Types are strict: numeric strings and booleans are not
accepted in place of numbers. Unknown fields are rejected. `serialno` is
trimmed and must contain 1–128 characters after trimming.

| Field | JSON type | Accepted range / constraint | Meaning |
|---|---|---|---|
| `wifi` | integer | `-120..0` | Wi-Fi RSSI in dBm |
| `rco2` | finite number | `0..10000` | CO2 in ppm |
| `pm02` | finite number | `0..1000` | PM2.5 in µg/m³ |
| `pm10` | finite number | `0..1000` | PM10 in µg/m³ |
| `atmp` | finite number | `-40..85` | Temperature in °C |
| `rhum` | finite number | `0..100` | Relative humidity in % |
| `serialno` | string | 1–128 non-whitespace characters | Device identifier |

Example request:

```json
{
  "wifi": -52,
  "rco2": 850,
  "pm02": 8,
  "pm10": 12,
  "atmp": 22.4,
  "rhum": 45.1,
  "serialno": "esp32:30pin_01"
}
```

**Response and status codes**

| Status | Meaning |
|---:|---|
| `200` | Telemetry accepted; response contains `status`, `anomaly_score` (`0..1`), `anomaly_flag` (`0` or `1`), and `reason` |
| `401` | Missing, malformed, or incorrect Bearer token; response includes `WWW-Authenticate: Bearer` |
| `422` | Missing field, wrong type, empty identifier, unknown field, non-finite value, or physical value outside its accepted range |
| `503` | Model or service is not ready |

The service derives CO2 change per second (`d[CO2]/dt`), the PM2.5/PM10 ratio,
and 15-minute temperature/humidity EMA deltas before applying the calibrated
Isolation Forest score. The score is EMA-smoothed; three consecutive smoothed
scores above `0.65` confirm a model anomaly (`0.80` is the critical-spike
threshold). Deterministic sensor faults are flagged immediately.

### `GET /metrics`

Returns Prometheus text exposition from the latest telemetry. No Authorization
header is required; access is intended for Prometheus on the Compose network.
Returns `200` with `text/plain; version=0.0.4` when the service is running.

### `GET /health`

Returns `200` with `{"status":"ok"}` after the model is loaded, or `503` while
the service is not ready. No Authorization header is required; Compose uses
this endpoint for the AI service healthcheck.

## Run tests

The AI image includes the test dependencies and Compose mounts the test suite
read-only into the container.

```powershell
# Local run (Python 3.11+ with dependencies installed)
py -3.13 -m pip install -r .\backend\ai_service\requirements-dev.txt
py -3.13 -m pytest -v

# In-container run; start the stack first
docker compose exec ai-service pytest -v /workspace/backend/tests
```

## Verify the live dashboard

After `docker compose ps` reports all services healthy:

1. Send telemetry with the `.env` token using the PowerShell commands below.
2. Open `http://localhost:3000` and sign in with `GF_SECURITY_ADMIN_USER` and
   `GF_SECURITY_ADMIN_PASSWORD` from `.env`.
3. Open the provisioned **AirPulse Indoor Air Quality** dashboard and confirm
   its panels show data.
   The Prometheus UI is available at `http://localhost:9090`.

```powershell
$token = ((Select-String '^API_TOKEN=' .env).Line -split '=', 2)[1]
$body = '{"wifi":-52,"rco2":850,"pm02":8,"pm10":12,"atmp":22.4,"rhum":45.1,"serialno":"esp32:30pin_01"}'
Invoke-RestMethod -Method Post -Uri http://localhost:8000/telemetry `
  -Headers @{ Authorization = "Bearer $token" } `
  -ContentType 'application/json' -Body $body
Invoke-RestMethod http://localhost:8000/health
Invoke-WebRequest http://localhost:9090/-/healthy
Invoke-WebRequest http://localhost:3000/api/health
```

## Hardware Wiring

Use a 30-pin ESP32 Dev Board on the breadboard with the USB-C connector facing
up. Mount the board across columns B–J and rows 3–17. Bridge the left and right
blue ground rails with a black jumper on row 29 to provide common ground. The
PMS5003 and MH-Z19C connect through solderless plug-and-play adapters; do not
cut or strip their sensor cables.

| Component / Adapter | Adapter or Component Pin | ESP32 GPIO / Bus | Breadboard Connection (Row 1 at Top) |
| :--- | :--- | :--- | :--- |
| **ESP32 (Right – 5V)** | `VIN` / `GND` | Power Input | `J3` -> Right `+` rail (5V) / `J4` -> Right `-` rail (GND) |
| **ESP32 (Left – 3.3V)** | `3V3` / `GND` | 3.3V Output | `A3` -> Left `+` rail (3.3V) / `A4` -> Left `-` rail (GND) |
| **Common Ground** | Left & Right `-` Rails | GND | Black jumper on **Row 29** bridging both blue `-` rails |
| **PMS5003** via **1.25mm-to-2.54mm Breakout Adapter Board** | `VCC` / `GND` | 5V Power | `VCC` -> Right `+` rail (5V) / `GND` -> `-` GND rail |
| **PMS5003** via **1.25mm-to-2.54mm Breakout Adapter Board** | `RXD` / `TXD` | `UART1` (`GPIO 19` / `GPIO 18`) | `RXD` -> `GPIO 19` (`D19`) / `TXD` -> `GPIO 18` (`D18`); leave `SET` and `RST` unconnected |
| **MH-Z19C (CO2)** via **7-pin JST 1.25mm to 2.54mm DuPont Adapter Cable** | `Vin` / `GND` | 5V Power | `Vin` -> Right `+` rail (5V) / `GND` -> `-` GND rail |
| **MH-Z19C (CO2)** via **7-pin JST 1.25mm to 2.54mm DuPont Adapter Cable** | `TX` / `RX` | `UART2` (`GPIO 16` / `GPIO 17`) | `TX` -> `GPIO 16` (`RX2`) / `RX` -> `GPIO 17` (`TX2`); remaining 3 adapter pins unused |
| **Sensirion SHT35** | `VCC` / `GND` | 3.3V Power | Left `+` rail (3.3V) / `-` GND rail |
| **Sensirion SHT35** | `SDA` / `SCL` | Shared `I2C` (`GPIO 21` / `GPIO 22`, address `0x44`) | `SDA` -> **Row 22** (`A13`/`D21`) / `SCL` -> **Row 23** (`A16`/`D22`) |
| **0.96" SSD1306 OLED** | `VCC` / `GND` | 3.3V Power | Left `+` rail (3.3V) / `-` GND rail |
| **0.96" SSD1306 OLED** | `SDA` / `SCL` | Shared `I2C` (`GPIO 21` / `GPIO 22`, address `0x3C`) | `SDA` -> **Row 22** (`A13`/`D21`) / `SCL` -> **Row 23** (`A16`/`D22`) |

### Bill of Materials

- 30-pin ESP32 Dev Board (`esp32dev`)
- Plantower PMS5003 particulate-matter sensor
- PMS5003 1.25mm-to-2.54mm breakout adapter board
- MH-Z19C CO2 sensor
- 7-pin JST 1.25mm to 2.54mm DuPont adapter cable
- Sensirion SHT35 temperature/humidity sensor
- 0.96" SSD1306 OLED display
- Breadboard, jumper wires, and USB-C cable

## Flash the ESP32 firmware

Connect the ESP32 over USB, then from PowerShell:

```powershell
Set-Location .\firmware
pio run -t upload
pio run -t uploadfs
pio device monitor
```

On first boot, connect to the `AirPulse-Setup` Wi-Fi portal. Configure
`ai_server_url` as `http://<DOCKER_HOST_LAN_IP>:8000/telemetry` and set
`api_token` to the same value as `API_TOKEN` in `.env`. Use the Docker host's
Wi-Fi/LAN IPv4 address, not `localhost` or the Compose-only hostname
`ai-service`. The firmware project setup is documented in
[firmware/README.md](./firmware/README.md).

For hardware-independent API and dashboard checks, use the test payload and
verification commands in the sections above. Compose logs can be followed with:

```powershell
docker compose logs -f ai-service
```

## Model and service notes

Per-device CO2 rates, 15-minute temperature/humidity EMA deltas, and rolling
sensor history are kept in process memory and reset when the service restarts.
The Isolation Forest and its scaler are stored as `model.joblib` and
`scaler.joblib` in the container's model directory. Rebuild the image to
retrain them with `docker compose build --no-cache ai-service`.

## Scrum Sprint 2 Deliverables & GitFlow

- **US-01 — On-device real-time metrics:** the ESP32 samples sensors on a
  `millis()` cadence, refreshes the 0.96" SSD1306 OLED (`0x3C`) every 3 seconds,
  and displays CO2, PM2.5/PM10, temperature/humidity, AI status, and
  `ERR: SENSOR OFF` when a sensor is disconnected. WiFiManager provisioning
  and HTTP telemetry delivery run separately from the sampling/display loop.
- **US-02 — Grafana dashboard and alerts:** the provisioned dashboard includes
  time-series views, live CO2 and PM2.5 gauges, critical thresholds at
  1,000 ppm and 35 µg/m³, and a `SENSOR DISCONNECTED / NO DATA` telemetry
  state. Prometheus evaluates the provisioned threshold and missing-data
  alert rules every 3 seconds.
- **US-03 — AI anomaly detection:** the Python 3.11 FastAPI service uses an
  Isolation Forest with CO2-rate, PM ratio, and 15-minute temperature/humidity
  EMA-delta features. It applies EMA smoothing, immediately flags deterministic
  sensor faults, and debounces model anomalies across three samples above
  `0.65` (`0.80` is the critical-spike threshold). Tests live in
  `backend/tests/test_ai_engine.py`.
- **US-04 — Wireless provisioning:** WiFiManager opens the `AirPulse-Setup`
  captive portal for 2.4 GHz Wi-Fi credentials, `ai_server_url`, and
  `api_token` without blocking the sensor loop. Network and service settings
  persist in NVS `Preferences`;
  LittleFS buffers up to 500 records in `/buffer.jsonl`.
- **Hardware standard:** 30-pin ESP32 Dev Board on a breadboard with MH-Z19C,
  PMS5003, SHT35 (`0x44`), and 0.96" SSD1306 OLED (`0x3C`). The PMS5003 and
  MH-Z19C use 1.25mm-to-2.54mm solderless adapters; UART1/UART2 and I2C
  (`GPIO 21/22`) follow the wiring table above.
- **GitFlow:** `main` contains release-ready increments; `develop` integrates
  sprint work. User-story branches are
  `feature/us-01-oled-display`, `feature/us-02-grafana-alerts`,
  `feature/us-03-ai-anomaly-engine`, and `feature/us-04-wifimanager`.
  Completed increments are merged into `develop`, then promoted to `main`
  and tagged.
