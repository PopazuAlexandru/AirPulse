# AirPulse ESP32 firmware

PlatformIO firmware for an ESP32 Dev Board (`esp32dev`) with an ENS160 air
quality sensor, SHT35 temperature/humidity sensor, and SSD1306 OLED display.

## Wiring

| Device | Device pin | ESP32 GPIO |
| --- | --- | --- |
| ENS160, SHT35, and OLED | 3V3 | 3V3 |
| ENS160, SHT35, and OLED | GND | GND |
| ENS160, SHT35, and OLED | SDA | 21 |
| ENS160, SHT35, and OLED | SCL | 22 |

The I2C addresses are `0x44` for SHT35, `0x52` or `0x53` for ENS160, and
`0x3C` for the OLED. Ensure all modules share ground and use 3.3 V-compatible
logic.

## Build and upload

From this directory, use `pio run`, `pio run -t upload`, and `pio device
monitor`. Format the LittleFS image with `pio run -t uploadfs` when needed.
Serial output is configured for 115200 baud.

At startup the device attempts saved Wi-Fi credentials and opens the
`AirPulse-Setup` provisioning portal when needed. Set `ai_server_url` and
`api_token` there. Both values are retained in ESP32 NVS. When telemetry cannot
be delivered, JSON Lines records are retained in LittleFS at `/buffer.jsonl`
with a 500-record cap; queued records are sent before live samples resume.
LittleFS is formatted automatically on mount failure, which can discard an
unreadable/corrupt queue.

SHT35 single-shot I2C readings are validated with the sensor CRC and passed
to the ENS160 for environmental compensation before its eCO2, TVOC, and AQI
measurement. `ERR: SENSOR OFF` is shown only when the SHT35 or ENS160 fails to
respond over I2C. The custom partition table provides a 2 MiB application slot
and 1.875 MiB LittleFS area (without an OTA application slot). Sampling and
OLED refresh use `millis()` timers; HTTP delivery runs in a separate FreeRTOS
task, and the WiFiManager portal is serviced non-blockingly so both can
continue during provisioning.
