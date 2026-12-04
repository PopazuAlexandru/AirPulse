# US-01: On-Device Real-Time Metrics Display

The 0.96-inch SSD1306 OLED presents live CO2, PM2.5/PM10, temperature/humidity, and AI anomaly status for room occupants.

## Device behavior

- Initialize the OLED on I2C address `0x3C` and the sensor on I2C address `0x44`, with UART1/UART2 initialized, within 5 seconds of boot.
- Refresh the display every 3000 ms using a non-blocking `millis()` cadence.
- Show `ERR: SENSOR OFF` when a required sensor is unavailable.

Technical tasks: TASK-101 (metrics layout and startup), TASK-102 (refresh and fault handling).
