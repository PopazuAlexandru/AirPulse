#pragma once

#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Arduino.h>

#include "Config.h"
#include "Sensors.h"
#include "Telemetry.h"

class DisplayUi {
 public:
  bool begin() {
    if (!display_.begin(SSD1306_SWITCHCAPVCC, AirPulseConfig::OLED_ADDRESS)) {
      Serial.println("[display] SSD1306 initialization failed");
      return false;
    }
    display_.clearDisplay();
    display_.setTextColor(SSD1306_WHITE);
    display_.setTextSize(1);
    display_.display();
    ready_ = true;
    return true;
  }

  void render(const SensorReadings& readings, bool wifiConnected, int wifiRssi,
              const AiStatus& aiStatus, TelemetryState telemetryState,
              bool sensorOffline) {
    if (!ready_) {
      return;
    }
    display_.clearDisplay();
    display_.setTextColor(SSD1306_WHITE);
    display_.setCursor(0, 0);
    if (sensorOffline) {
      display_.print("SENS OFF");
    } else {
      display_.print("AirPulse");
    }
    display_.setCursor(56, 0);
    if (wifiConnected) {
      display_.printf("WiFi:%ddBm", wifiRssi);
    } else {
      display_.print("WiFi:OFFLINE");
    }
    display_.drawFastHLine(0, 9, 128, SSD1306_WHITE);

    display_.setCursor(0, 11);
    if (readings.hasTemperatureHumidity) {
      display_.printf("Temp: %.1f C", readings.temperatureC);
    } else {
      display_.print("Temp: --.- C");
    }

    display_.setCursor(0, 20);
    if (readings.hasTemperatureHumidity) {
      display_.printf("Hum: %.1f%%", readings.humidityPercent);
    } else {
      display_.print("Hum: --.-%");
    }

    display_.setCursor(0, 29);
    if (readings.hasAirQuality) {
      display_.printf("eCO2: %u ppm", readings.co2Ppm);
    } else {
      display_.print("eCO2: -- ppm");
    }

    display_.setCursor(0, 38);
    if (readings.hasAirQuality) {
      display_.printf("TVOC: %u ppb", readings.tvocPpb);
    } else {
      display_.print("TVOC: -- ppb");
    }

    const bool anomaly = aiStatus.available && aiStatus.anomalyFlag == 1;
    display_.setCursor(0, 47);
    if (readings.hasAirQuality) {
      display_.printf("AQI: %u %s", readings.aqi, aqiLabel(readings.aqi));
    } else {
      display_.print("AQI: --");
    }

    if (anomaly) {
      display_.fillRect(0, 55, 128, 9, SSD1306_WHITE);
      display_.setTextColor(SSD1306_BLACK);
    } else {
      display_.setTextColor(SSD1306_WHITE);
    }
    display_.setCursor(2, 56);
    display_.print("API:");
    switch (telemetryState) {
      case TelemetryState::Online:
        display_.print("OK");
        break;
      case TelemetryState::Offline:
        display_.print("OFF");
        break;
      case TelemetryState::Failed:
        display_.print("FAIL");
        break;
      case TelemetryState::Waiting:
        display_.print("WAIT");
        break;
    }
    display_.print(" AI:");
    if (!aiStatus.available) {
      display_.print("WAIT");
    } else if (anomaly) {
      display_.print("ALERT");
    } else {
      display_.print("NORMAL");
    }
    display_.display();
  }

 private:
  static const char* aqiLabel(uint8_t aqi) {
    switch (aqi) {
      case 1:
        return "Excellent";
      case 2:
        return "Good";
      case 3:
        return "Moderate";
      case 4:
        return "Poor";
      case 5:
        return "Unhealthy";
      default:
        return "Invalid";
    }
  }

  Adafruit_SSD1306 display_{128, 64, &Wire, -1};
  bool ready_ = false;
};
