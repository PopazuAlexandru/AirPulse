# US-03: AI-Driven Anomaly Detection and Risk Scoring

The FastAPI `POST /telemetry` contract accepts Bearer-authenticated telemetry and uses an Isolation Forest to detect non-linear spikes and sensor drift.

## Features and response behavior

- Derive `d[CO2]/dt`, the PM2.5/PM10 ratio, and 15-minute EMA deltas from telemetry.
- Return a calibrated anomaly score from 0.0 to 1.0.
- Debounce anomaly detections across 3 consecutive samples and set `airpulse_anomaly_flag = 1` within 1.5 seconds of the qualifying sequence.
