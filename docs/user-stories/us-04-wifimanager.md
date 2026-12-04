# US-04: Wireless Captive Portal Provisioning

WiFiManager provides an `AirPulse-Setup` access point and captive portal so an IoT administrator can configure Wi-Fi and the backend endpoint without changing firmware.

## Provisioning behavior

- Launch the `AirPulse-Setup` access point on boot when network provisioning is required.
- Persist Wi-Fi credentials, `ai_server_url`, and `api_token` in NVS Preferences so the settings remain available after restart.
