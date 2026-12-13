#pragma once

#include <Arduino.h>
#include <ScioSense_ENS160.h>
#include <Wire.h>

#include "Config.h"

struct SensorReadings {
  uint16_t co2Ppm = 0;
  uint16_t tvocPpb = 0;
  uint8_t aqi = 0;
  float temperatureC = 0.0F;
  float humidityPercent = 0.0F;
  bool hasAirQuality = false;
  bool hasTemperatureHumidity = false;
};

class Sht35Driver {
 public:
  void begin() {
    Wire.begin(AirPulseConfig::I2C_SDA_PIN, AirPulseConfig::I2C_SCL_PIN);
    Wire.setTimeOut(50);
  }

  bool read(float& temperatureC, float& humidityPercent) {
    Wire.beginTransmission(AirPulseConfig::SHT35_ADDRESS);
    Wire.write(0x24);
    Wire.write(0x00);
    if (Wire.endTransmission() != 0) {
      return false;
    }

    delay(16);
    if (Wire.requestFrom(static_cast<uint8_t>(AirPulseConfig::SHT35_ADDRESS),
                         static_cast<uint8_t>(6)) != 6) {
      return false;
    }

    uint8_t data[6];
    for (uint8_t& value : data) {
      value = static_cast<uint8_t>(Wire.read());
    }
    if (crc8(data, 2) != data[2] || crc8(data + 3, 2) != data[5]) {
      return false;
    }

    const uint16_t rawTemperature =
        (static_cast<uint16_t>(data[0]) << 8) | data[1];
    const uint16_t rawHumidity =
        (static_cast<uint16_t>(data[3]) << 8) | data[4];
    temperatureC = -45.0F + (175.0F * rawTemperature / 65535.0F);
    humidityPercent = 100.0F * rawHumidity / 65535.0F;
    return temperatureC >= -40.0F && temperatureC <= 125.0F &&
           humidityPercent >= 0.0F && humidityPercent <= 100.0F;
  }

 private:
  uint8_t crc8(const uint8_t* data, size_t length) const {
    uint8_t crc = 0xFF;
    for (size_t i = 0; i < length; ++i) {
      crc ^= data[i];
      for (uint8_t bit = 0; bit < 8; ++bit) {
        crc = (crc & 0x80) != 0
                  ? static_cast<uint8_t>((crc << 1) ^ 0x31)
                  : static_cast<uint8_t>(crc << 1);
      }
    }
    return crc;
  }
};

class Ens160Driver {
 public:
  bool begin() {
    sensorAt53_.setI2C(AirPulseConfig::I2C_SDA_PIN,
                       AirPulseConfig::I2C_SCL_PIN);
    sensorAt52_.setI2C(AirPulseConfig::I2C_SDA_PIN,
                       AirPulseConfig::I2C_SCL_PIN);

    if (sensorAt53_.begin()) {
      sensor_ = &sensorAt53_;
      address_ = ENS160_I2CADDR_1;
    } else if (sensorAt52_.begin()) {
      sensor_ = &sensorAt52_;
      address_ = ENS160_I2CADDR_0;
    } else {
      return false;
    }

    if (!sensor_->setMode(ENS160_OPMODE_STD)) {
      sensor_ = nullptr;
      return false;
    }
    return true;
  }

  bool isConnected() const {
    if (sensor_ == nullptr) {
      return false;
    }
    Wire.beginTransmission(address_);
    return Wire.endTransmission() == 0;
  }

  bool setEnvironment(float temperatureC, float humidityPercent) {
    return sensor_ != nullptr &&
           sensor_->set_envdata(temperatureC, humidityPercent) == 0;
  }

  bool measure() {
    if (sensor_ == nullptr) {
      return false;
    }

    const uint32_t startedAtMs = millis();
    while (!measurementDataReady()) {
      if (millis() - startedAtMs >=
          AirPulseConfig::ENS160_MEASUREMENT_TIMEOUT_MS) {
        return false;
      }
      delay(5);
    }
    return sensor_->measure(true);
  }

  uint16_t co2Ppm() const {
    return sensor_->geteCO2();
  }

  uint16_t tvocPpb() const {
    return sensor_->getTVOC();
  }

  uint8_t aqi() const {
    return sensor_->getAQI();
  }

 private:
  bool measurementDataReady() const {
    Wire.beginTransmission(address_);
    Wire.write(ENS160_REG_DATA_STATUS);
    if (Wire.endTransmission() != 0 ||
        Wire.requestFrom(address_, static_cast<uint8_t>(1)) != 1) {
      return false;
    }
    return (Wire.read() & ENS160_DATA_STATUS_NEWDAT) != 0;
  }

  ScioSense_ENS160 sensorAt53_{ENS160_I2CADDR_1};
  ScioSense_ENS160 sensorAt52_{ENS160_I2CADDR_0};
  ScioSense_ENS160* sensor_ = nullptr;
  uint8_t address_ = 0;
};
