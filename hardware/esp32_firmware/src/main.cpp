#include <Arduino.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <math.h>
#include <time.h>

#ifdef DT_USE_LOCAL_CONFIG
#include "config.h"
#endif
#include "config_defaults.h"

#include "telemetry_contract.h"

namespace {

WiFiClient g_wifi_client;
PubSubClient g_mqtt_client(g_wifi_client);
dt_fw::BoundedFrameBuffer<64> g_buffer;

uint32_t g_sequence_no = 1;
unsigned long g_last_sample_ms = 0;
unsigned long g_last_reconnect_ms = 0;

volatile uint32_t g_rpm_pulses = 0;
portMUX_TYPE g_rpm_mux = portMUX_INITIALIZER_UNLOCKED;

constexpr int PIN_TEMP_ADC = 34;
constexpr int PIN_VIB_ADC = 35;
constexpr int PIN_PRESSURE_ADC = 32;
constexpr int PIN_CURRENT_ADC = 33;
constexpr int PIN_RPM_PULSE = 27;

void IRAM_ATTR onRpmPulse() {
  portENTER_CRITICAL_ISR(&g_rpm_mux);
  ++g_rpm_pulses;
  portEXIT_CRITICAL_ISR(&g_rpm_mux);
}

void formatIsoUtcNow(char* out, size_t len) {
  struct tm tm_info;
  if (getLocalTime(&tm_info, 10)) {
    strftime(out, len, "%Y-%m-%dT%H:%M:%SZ", &tm_info);
    return;
  }
  // Fallback deterministic monotonic timestamp until NTP locks
  const unsigned long sec = millis() / 1000UL;
  snprintf(out, len, "1970-01-01T%02lu:%02lu:%02luZ", (sec / 3600) % 24, (sec / 60) % 60, sec % 60);
}

dt_fw::TelemetryFrame buildAdcFrame(
    const char* channel,
    const char* unit,
    int adc_raw,
    double scale_gain,
    double offset,
    const char* ts_utc) {
  dt_fw::TelemetryFrame frame{};
  frame.sequence_no = g_sequence_no++;
  strncpy(frame.channel, channel, sizeof(frame.channel) - 1);
  strncpy(frame.unit, unit, sizeof(frame.unit) - 1);
  strncpy(frame.observed_at, ts_utc, sizeof(frame.observed_at) - 1);

  if (adc_raw < 0) {
    frame.has_value = false;
    frame.quality = dt_fw::QualityFlag::kMissing;
  } else if (adc_raw == 0 || adc_raw >= 4095) {
    frame.value = adc_raw * scale_gain + offset;
    frame.has_value = true;
    frame.quality = dt_fw::QualityFlag::kClipped;
  } else {
    frame.value = adc_raw * scale_gain + offset;
    frame.has_value = true;
    frame.quality = dt_fw::QualityFlag::kValid;
  }
  return frame;
}

void ensureConnectivity() {
  if (WiFi.status() != WL_CONNECTED) {
    return;
  }
  if (g_mqtt_client.connected()) {
    return;
  }
  const unsigned long now_ms = millis();
  if (now_ms - g_last_reconnect_ms < 2000UL) {
    return;
  }
  g_last_reconnect_ms = now_ms;
  g_mqtt_client.connect(DT_SOURCE_ID);
}

void flushBufferedFrames() {
  if (!g_mqtt_client.connected()) {
    return;
  }
  char payload[512];
  char topic[128];
  dt_fw::TelemetryFrame head{};
  uint8_t max_per_tick = 8;
  while (max_per_tick-- > 0 && g_buffer.peek(head)) {
    snprintf(topic, sizeof(topic), "digital-twin/v1/telemetry/%s/%s", DT_SOURCE_ID, head.channel);
    const size_t n = dt_fw::SerializeTelemetryPayload(
        payload,
        sizeof(payload),
        head,
        DT_SOURCE_ID,
        DT_MACHINE_ID,
        DT_SOURCE_CREDENTIAL,
        DT_FIRMWARE_REVISION,
        DT_PROFILE_VERSION);
    if (n == 0 || n >= sizeof(payload)) {
      g_buffer.pop();
      continue;
    }
    if (g_mqtt_client.publish(topic, payload)) {
      g_buffer.pop();
    } else {
      break;  // Retain buffered head for retry with identical sequence/event_id
    }
  }
}

void sampleSensors(const char* ts_utc) {
#if DT_ENABLE_TEMPERATURE
  g_buffer.push(buildAdcFrame("temperature", "°C", analogRead(PIN_TEMP_ADC), 0.0366, 15.0, ts_utc));
#endif
#if DT_ENABLE_VIBRATION
  g_buffer.push(buildAdcFrame("vibration", "m/s²", analogRead(PIN_VIB_ADC), 0.00488, 0.0, ts_utc));
#endif
#if DT_ENABLE_PRESSURE
  g_buffer.push(buildAdcFrame("pressure", "bar", analogRead(PIN_PRESSURE_ADC), 0.00293, 0.0, ts_utc));
#endif
#if DT_ENABLE_CURRENT
  g_buffer.push(buildAdcFrame("current", "A", analogRead(PIN_CURRENT_ADC), 0.00976, 0.0, ts_utc));
#endif
#if DT_ENABLE_RPM
  uint32_t pulses = 0;
  portENTER_CRITICAL(&g_rpm_mux);
  pulses = g_rpm_pulses;
  g_rpm_pulses = 0;
  portEXIT_CRITICAL(&g_rpm_mux);
  dt_fw::TelemetryFrame rpm_frame{};
  rpm_frame.sequence_no = g_sequence_no++;
  strncpy(rpm_frame.channel, "rpm", sizeof(rpm_frame.channel) - 1);
  strncpy(rpm_frame.unit, "RPM", sizeof(rpm_frame.unit) - 1);
  strncpy(rpm_frame.observed_at, ts_utc, sizeof(rpm_frame.observed_at) - 1);
  rpm_frame.value = static_cast<double>(pulses) * 60.0;
  rpm_frame.has_value = true;
  rpm_frame.quality = dt_fw::QualityFlag::kValid;
  g_buffer.push(rpm_frame);
#endif
}

}  // namespace

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  pinMode(PIN_RPM_PULSE, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_RPM_PULSE), onRpmPulse, RISING);

  WiFi.mode(WIFI_STA);
  WiFi.begin(DT_WIFI_SSID, DT_WIFI_PASSWORD);
  configTime(0, 0, "pool.ntp.org", "time.nist.gov");

  g_mqtt_client.setServer(DT_MQTT_BROKER_HOST, DT_MQTT_BROKER_PORT);
  g_mqtt_client.setBufferSize(512);
}

void loop() {
  ensureConnectivity();
  g_mqtt_client.loop();

  const unsigned long now_ms = millis();
  if (now_ms - g_last_sample_ms >= 1000UL) {
    g_last_sample_ms = now_ms;
    char ts_utc[32];
    formatIsoUtcNow(ts_utc, sizeof(ts_utc));
    sampleSensors(ts_utc);
  }
  flushBufferedFrames();
}
