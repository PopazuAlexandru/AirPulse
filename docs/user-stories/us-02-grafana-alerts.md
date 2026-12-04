# US-02: Executive Grafana Dashboard and Threshold Alerting

The executive dashboard gives facility managers historical air-quality trends and real-time alerts from Prometheus telemetry.

## Dashboard and alert behavior

- Scrape telemetry every 3 seconds and render the dashboard in under 1.5 seconds.
- Raise a critical red alert when CO2 exceeds 1,000 ppm or PM2.5 exceeds 35 µg/m³.
- Display `SENSOR DISCONNECTED / NO DATA` when telemetry is unavailable; missing data must not appear healthy.

Technical tasks: TASK-201 (dashboard and trends), TASK-202 (threshold alerts and no-data fallback).
