# AirPulse

AirPulse combines an ESP32 indoor-air monitor with an authenticated FastAPI
ingestion service, Prometheus metrics, and a provisioned Grafana dashboard.

## Architecture

```mermaid
flowchart LR
    H["SHT35 temperature/humidity"] -->|"I2C (GPIO 21/22)"| E["ESP32"]
    Q["ENS160 eCO2/TVOC/AQI"] -->|"I2C (GPIO 21/22)"| E
    E -->|"I2C (GPIO 21/22)"| O["SSD1306 OLED"]
    E -->|"POST /telemetry (Bearer token)"| A["FastAPI service"]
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

Required fields are marked below. Types are strict: numeric strings and
booleans are not accepted in place of numbers. Unknown fields are rejected.
`serialno` is trimmed and must contain 1–128 characters after trimming.

| Field | JSON type | Accepted range / constraint | Meaning |
|---|---|---|---|
| `wifi` | integer | Required; `-120..0` | Wi-Fi RSSI in dBm |
| `co2_ppm` (`rco2` accepted for older clients) | finite number | Required; `0..10000` | ENS160 equivalent CO2 in ppm |
| `tvoc_ppb` | integer | `0..65535`; defaults to `0` | ENS160 TVOC in ppb |
| `aqi` | integer | `0..5`; `1..5` when measured, defaults to `0` | ENS160 AQI |
| `pm1_0` | finite number | `0..1000`; defaults to `0` | PM1.0 in µg/m³; zero when no particulate sensor is installed |
| `pm2_5` (`pm02` accepted for older clients) | finite number | `0..1000`; defaults to `0` | PM2.5 in µg/m³; zero when no particulate sensor is installed |
| `pm10` | finite number | `0..1000`; defaults to `0` | PM10 in µg/m³; zero when no particulate sensor is installed |
| `atmp` | finite number | Required; `-40..85` | Temperature in °C |
| `rhum` | finite number | Required; `0..100` | Relative humidity in % |
| `serialno` | string | Required; 1–128 non-whitespace characters | Device identifier |

Example request:

```json
{
  "wifi": -52,
  "co2_ppm": 850,
  "tvoc_ppb": 85,
  "aqi": 2,
  "pm1_0": 0,
  "pm2_5": 0,
  "pm10": 0,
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

The service exports eCO2, TVOC, AQI, temperature, humidity, Wi-Fi, and the
legacy particulate metrics. It derives eCO2 change per second (`d[CO2]/dt`),
the PM2.5/PM10 ratio, and 15-minute temperature/humidity EMA deltas before
applying the calibrated Local Outlier Factor score. The score is EMA-smoothed;
three consecutive smoothed scores above `0.65` confirm a model anomaly (`0.80`
is the critical-spike threshold). Deterministic sensor faults are flagged
immediately.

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
$body = '{"wifi":-52,"co2_ppm":850,"tvoc_ppb":85,"aqi":2,"pm1_0":0,"pm2_5":0,"pm10":0,"atmp":22.4,"rhum":45.1,"serialno":"esp32:30pin_01"}'
Invoke-RestMethod -Method Post -Uri http://localhost:8000/telemetry `
  -Headers @{ Authorization = "Bearer $token" } `
  -ContentType 'application/json' -Body $body
Invoke-RestMethod http://localhost:8000/health
Invoke-WebRequest http://localhost:9090/-/healthy
Invoke-WebRequest http://localhost:3000/api/health
```

### Run a live anomaly simulation

The simulation script reads `API_TOKEN` from `.env` and sends telemetry to
`http://localhost:8000/telemetry` by default.

```powershell
py -3.13 .\scripts\simulate_anomalies.py --mode normal
py -3.13 .\scripts\simulate_anomalies.py --mode anomaly
py -3.13 .\scripts\simulate_anomalies.py --mode ramp
```

The `ramp` mode sends a gradual transition from normal indoor readings to
severe readings so the anomaly score and confirmation state can be observed in
Grafana. Use `--url`, `--interval`, `--count`, or `--env-file` to override the
defaults.

## Hardware Wiring

Use a 30-pin ESP32 Dev Board on the breadboard with the USB-C connector facing
up. Mount the board across columns B–J and rows 3–17. Bridge the left and right
blue ground rails with a black jumper on row 29 to provide common ground. The
SHT35, ENS160, and OLED share the ESP32's 3.3V I2C bus.

| Component / Adapter | Adapter or Component Pin | ESP32 GPIO / Bus | Breadboard Connection (Row 1 at Top) |
| :--- | :--- | :--- | :--- |
| **ESP32 power** | `3V3` / `GND` | 3.3V / common ground | `A3` -> Left `+` rail (3.3V) / `A4` -> Left `-` rail (GND) |
| **Common Ground** | Left & Right `-` Rails | GND | Black jumper on **Row 29** bridging both blue `-` rails |
| **Sensirion SHT35** | `VCC` / `GND` | 3.3V Power | Left `+` rail (3.3V) / `-` GND rail |
| **ENS160** | `VCC` / `GND` | 3.3V Power | Left `+` rail (3.3V) / `-` GND rail |
| **0.96" SSD1306 OLED** | `VCC` / `GND` | 3.3V Power | Left `+` rail (3.3V) / `-` GND rail |
| **Shared I2C bus** | All three devices: `SDA` / `SCL` | `GPIO 21` SDA / `GPIO 22` SCL | Connect all `SDA` pins to `D21` and all `SCL` pins to `D22`; addresses: SHT35 `0x44`, ENS160 `0x52` or `0x53`, OLED `0x3C` |

### Bill of Materials

- 30-pin ESP32 Dev Board (`esp32dev`)
- ENS160 air quality sensor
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
  and displays eCO2, TVOC, AQI, temperature/humidity, and AI status.
  `ERR: SENSOR OFF` is shown only when the SHT35 or ENS160 fails on I2C.
  WiFiManager provisioning and HTTP telemetry delivery run separately from
  the sampling/display loop.
- **US-02 — Grafana dashboard and alerts:** the provisioned dashboard includes
  time-series views for eCO2 and environmental readings. Legacy particulate
  metrics remain available with zero values when no particulate sensor is
  installed. Prometheus evaluates its provisioned rules every 3 seconds.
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
- **Hardware standard:** 30-pin ESP32 Dev Board with ENS160 (`0x52`/`0x53`),
  SHT35 (`0x44`), and 0.96" SSD1306 OLED (`0x3C`), all sharing I2C on
  `GPIO 21/22`.
- **GitFlow:** `main` contains release-ready increments; `develop` integrates
  sprint work. User-story branches are
  `feature/us-01-oled-display`, `feature/us-02-grafana-alerts`,
  `feature/us-03-ai-anomaly-engine`, and `feature/us-04-wifimanager`.
  Completed increments are merged into `develop`, then promoted to `main`
  and tagged.
