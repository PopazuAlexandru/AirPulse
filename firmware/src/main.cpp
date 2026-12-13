#include <Arduino.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiManager.h>
#include <freertos/FreeRTOS.h>
#include <freertos/portmacro.h>
#include <freertos/queue.h>

#include "Config.h"
#include "DisplayUi.h"
#include "OfflineBuffer.h"
#include "Sensors.h"
#include "Telemetry.h"

using namespace AirPulseConfig;

Preferences preferences;
WiFiManager wifiManager;
QueueHandle_t telemetryQueue = nullptr;
portMUX_TYPE aiStatusMux = portMUX_INITIALIZER_UNLOCKED;
WiFiManagerParameter* serverUrlParameter = nullptr;
WiFiManagerParameter* apiTokenParameter = nullptr;
char configuredServerUrl[192] = {};
char configuredApiToken[128] = {};

Sht35Driver temperatureHumiditySensor;
Ens160Driver ens160;
SensorReadings readings;
OfflineBuffer offlineBuffer;
TelemetryClient telemetryClient;
DisplayUi displayUi;
AiStatus aiStatus;

uint32_t lastAcquisitionMs = 0;
uint32_t lastDisplayMs = 0;
uint32_t telemetryDueMs = 0;
uint32_t wifiPortalStartedMs = 0;
bool telemetryPending = false;
bool storageReady = false;
bool telemetryWorkerReady = false;
bool wifiPortalActive = false;
bool sht35SensorOffline = false;
bool ens160SensorOffline = false;

struct TelemetryJob {
  char payload[256];
};

AiStatus copyAiStatus() {
  AiStatus snapshot;
  portENTER_CRITICAL(&aiStatusMux);
  snapshot = aiStatus;
  portEXIT_CRITICAL(&aiStatusMux);
  return snapshot;
}

TelemetryState telemetryState = TelemetryState::Waiting;

TelemetryState copyTelemetryState() {
  TelemetryState snapshot;
  portENTER_CRITICAL(&aiStatusMux);
  snapshot = telemetryState;
  portEXIT_CRITICAL(&aiStatusMux);
  return snapshot;
}

void updateTelemetryState(TelemetryState updatedState) {
  portENTER_CRITICAL(&aiStatusMux);
  telemetryState = updatedState;
  portEXIT_CRITICAL(&aiStatusMux);
}

void updateAiStatus(const AiStatus& updatedStatus) {
  if (!updatedStatus.available) {
    return;
  }
  portENTER_CRITICAL(&aiStatusMux);
  aiStatus = updatedStatus;
  portEXIT_CRITICAL(&aiStatusMux);
}

void persistNetworkParameters() {
  if (serverUrlParameter == nullptr || apiTokenParameter == nullptr) {
    return;
  }
  strlcpy(configuredServerUrl, serverUrlParameter->getValue(),
          sizeof(configuredServerUrl));
  strlcpy(configuredApiToken, apiTokenParameter->getValue(),
          sizeof(configuredApiToken));
  preferences.begin("airpulse", false);
  preferences.putString("ai_server_url", configuredServerUrl);
  preferences.putString("api_token", configuredApiToken);
  preferences.end();
  Serial.println("[wifi] Telemetry settings saved to NVS");
}

void loadNetworkParameters() {
  preferences.begin("airpulse", false);
  const String savedUrl =
      preferences.getString("ai_server_url", DEFAULT_AI_SERVER_URL);
  const String savedToken =
      preferences.getString("api_token", DEFAULT_API_TOKEN);
  preferences.end();

  strlcpy(configuredServerUrl, savedUrl.c_str(), sizeof(configuredServerUrl));
  strlcpy(configuredApiToken, savedToken.c_str(), sizeof(configuredApiToken));
}

void provisionWifi() {
  loadNetworkParameters();
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  wifiManager.setConfigPortalTimeout(
      AirPulseConfig::WIFI_CONFIG_PORTAL_TIMEOUT_MS / 1000);
  wifiManager.setConnectTimeout(20);
  wifiManager.setConfigPortalBlocking(false);

  serverUrlParameter = new WiFiManagerParameter(
      "ai_server_url", "AI server URL", configuredServerUrl,
      sizeof(configuredServerUrl) - 1);
  apiTokenParameter = new WiFiManagerParameter(
      "api_token", "API token", configuredApiToken,
      sizeof(configuredApiToken) - 1);
  wifiManager.addParameter(serverUrlParameter);
  wifiManager.addParameter(apiTokenParameter);
  wifiManager.setSaveConfigCallback(persistNetworkParameters);

  Serial.printf("[wifi] Starting provisioning AP: %s\n", WIFI_AP_NAME);
  if (!wifiManager.autoConnect(WIFI_AP_NAME)) {
    wifiPortalActive = true;
    wifiPortalStartedMs = millis();
    Serial.println("[wifi] Provisioning portal active; continuing offline");
  } else {
    Serial.printf("[wifi] Connected, IP=%s\n",
                  WiFi.localIP().toString().c_str());
  }

  persistNetworkParameters();
  telemetryClient.configure(configuredServerUrl, configuredApiToken);
}

void acquireSensors(uint32_t nowMs) {
  float temperatureC = 0.0F;
  float humidityPercent = 0.0F;
  if (temperatureHumiditySensor.read(temperatureC, humidityPercent)) {
    readings.temperatureC = temperatureC;
    readings.humidityPercent = humidityPercent;
    readings.hasTemperatureHumidity = true;
    sht35SensorOffline = false;
    if (!ens160.isConnected() ||
        !ens160.setEnvironment(temperatureC, humidityPercent) ||
        !ens160.measure()) {
      ens160SensorOffline = true;
      Serial.println("[sensor] ENS160 I2C read or measurement failed");
    } else {
      readings.co2Ppm = ens160.co2Ppm();
      readings.tvocPpb = ens160.tvocPpb();
      readings.aqi = ens160.aqi();
      readings.hasAirQuality = true;
      ens160SensorOffline = false;
    }
  } else {
    sht35SensorOffline = true;
    Serial.println("[sensor] SHT35 I2C read failed; retaining last valid sample");
  }
  telemetryDueMs = nowMs;
  telemetryPending = true;
}

bool postTelemetry(const String& payload) {
  AiStatus responseStatus;
  const bool accepted = telemetryClient.post(payload, responseStatus);
  if (accepted) {
    updateAiStatus(responseStatus);
  }
  return accepted;
}

void sendOrBufferTelemetry(const String& payload) {
  if (WiFi.status() != WL_CONNECTED) {
    updateTelemetryState(TelemetryState::Offline);
    if (!storageReady) {
      Serial.println("[storage] Buffer unavailable; telemetry cannot be persisted");
      return;
    }

    Serial.println("[telemetry] Wi-Fi offline; buffering sample");
    offlineBuffer.append(payload);
    return;
  }

  if (storageReady) {
    size_t flushed = 0;
    while (flushed < OFFLINE_FLUSH_BATCH_SIZE && offlineBuffer.hasRecords()) {
      String bufferedPayload;
      if (!offlineBuffer.peekFirst(bufferedPayload) ||
          !postTelemetry(bufferedPayload)) {
        Serial.println("[telemetry] Buffer flush paused; preserving queued records");
        break;
      }
      if (!offlineBuffer.removeFirst()) {
        Serial.println("[telemetry] Sent record remains queued after storage error");
        break;
      }
      ++flushed;
    }

    if (offlineBuffer.hasRecords()) {
      Serial.println("[telemetry] Buffer remains; sending live sample without draining queue");
    }
  }

  if (postTelemetry(payload)) {
    updateTelemetryState(TelemetryState::Online);
  } else {
    updateTelemetryState(TelemetryState::Failed);
    Serial.println("[telemetry] Live POST failed; buffering sample");
    if (storageReady) {
      offlineBuffer.append(payload);
    } else {
      Serial.println("[storage] Buffer unavailable; failed live telemetry cannot be persisted");
    }
  }
}

void telemetryWorker(void*) {
  TelemetryJob job;
  for (;;) {
    if (xQueueReceive(telemetryQueue, &job, portMAX_DELAY) == pdTRUE) {
      sendOrBufferTelemetry(String(job.payload));
    }
  }
}

void enqueueTelemetry() {
  if (!telemetryWorkerReady || telemetryQueue == nullptr) {
    updateTelemetryState(TelemetryState::Failed);
    Serial.println("[telemetry] Worker unavailable; sample was not queued");
    return;
  }
  const int wifiRssi = WiFi.status() == WL_CONNECTED ? WiFi.RSSI() : -100;
  const String payload = telemetryClient.createPayload(wifiRssi, readings);
  TelemetryJob job = {};
  if (strlcpy(job.payload, payload.c_str(), sizeof(job.payload)) >=
      sizeof(job.payload)) {
    updateTelemetryState(TelemetryState::Failed);
    Serial.println("[telemetry] Payload exceeds queue record capacity");
    return;
  }
  if (xQueueSend(telemetryQueue, &job, 0) != pdTRUE) {
    updateTelemetryState(TelemetryState::Failed);
    Serial.println("[telemetry] Queue full; sample was not queued");
  }
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  Serial.println("\n[AirPulse] Starting firmware");

  temperatureHumiditySensor.begin();
  sht35SensorOffline = false;
  ens160SensorOffline = !ens160.begin();
  if (ens160SensorOffline) {
    Serial.println("[sensor] ENS160 not detected at 0x53 or 0x52");
  }
  displayUi.begin();
  displayUi.render(readings, false, -100, aiStatus, telemetryState,
                   sht35SensorOffline || ens160SensorOffline);
  storageReady = offlineBuffer.begin();
  telemetryQueue = xQueueCreate(TELEMETRY_QUEUE_LENGTH, sizeof(TelemetryJob));
  if (telemetryQueue == nullptr) {
    Serial.println("[telemetry] Could not create telemetry queue");
  }

  Serial.println("[sensor] SHT35 and ENS160 use the shared I2C bus");

  provisionWifi();
  if (telemetryQueue != nullptr &&
      xTaskCreatePinnedToCore(telemetryWorker, "telemetry", 8192, nullptr, 1,
                              nullptr, 0) == pdPASS) {
    telemetryWorkerReady = true;
  } else {
    Serial.println("[telemetry] Could not start telemetry worker");
  }
  lastAcquisitionMs = millis() - ACQUISITION_INTERVAL_MS;
  lastDisplayMs = millis() - DISPLAY_REFRESH_INTERVAL_MS;
}

void loop() {
  const uint32_t nowMs = millis();
  if (wifiPortalActive) {
    wifiManager.process();
    if (WiFi.status() == WL_CONNECTED) {
      wifiPortalActive = false;
      Serial.printf("[wifi] Connected, IP=%s\n",
                    WiFi.localIP().toString().c_str());
    } else if (nowMs - wifiPortalStartedMs >=
               WIFI_CONFIG_PORTAL_TIMEOUT_MS) {
      wifiPortalActive = false;
      Serial.println("[wifi] Provisioning timed out; continuing offline");
    }
  }
  if (nowMs - lastAcquisitionMs >= ACQUISITION_INTERVAL_MS) {
    lastAcquisitionMs = nowMs;
    acquireSensors(nowMs);
  }

  if (telemetryPending &&
      static_cast<int32_t>(nowMs - telemetryDueMs) >= 0) {
    telemetryPending = false;
    enqueueTelemetry();
  }

  if (nowMs - lastDisplayMs >= DISPLAY_REFRESH_INTERVAL_MS) {
    lastDisplayMs = nowMs;
    const bool connected = WiFi.status() == WL_CONNECTED;
    displayUi.render(readings, connected, connected ? WiFi.RSSI() : -100,
                     copyAiStatus(), copyTelemetryState(),
                     sht35SensorOffline || ens160SensorOffline);
  }
}
