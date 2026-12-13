#pragma once

#include <Arduino.h>

namespace AirPulseConfig {
constexpr uint32_t SERIAL_BAUD = 115200;
constexpr int I2C_SDA_PIN = 21;
constexpr int I2C_SCL_PIN = 22;
constexpr uint8_t SHT35_ADDRESS = 0x44;
constexpr uint8_t OLED_ADDRESS = 0x3C;
constexpr uint32_t ACQUISITION_INTERVAL_MS = 3000;
constexpr uint32_t DISPLAY_REFRESH_INTERVAL_MS = 3000;
constexpr uint32_t ENS160_MEASUREMENT_TIMEOUT_MS = 1500;
constexpr uint32_t WIFI_CONFIG_PORTAL_TIMEOUT_MS = 180000;
constexpr size_t TELEMETRY_QUEUE_LENGTH = 16;
constexpr size_t OFFLINE_BUFFER_MAX_LINES = 500;
constexpr size_t OFFLINE_FLUSH_BATCH_SIZE = 5;
constexpr char SERIAL_NUMBER[] = "esp32:30pin_01";
constexpr char DEFAULT_AI_SERVER_URL[] =
    "http://192.168.1.100:8000/telemetry";
constexpr char DEFAULT_API_TOKEN[] = "change-me";
constexpr char WIFI_AP_NAME[] = "AirPulse-Setup";
}  // namespace AirPulseConfig
