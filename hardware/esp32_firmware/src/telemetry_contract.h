#pragma once

#include <ArduinoJson.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace dt_fw {

enum class QualityFlag : uint8_t {
  kValid = 0,
  kMissing = 1,
  kClipped = 2,
  kSensorFault = 3,
};

inline const char* QualityToString(QualityFlag q) {
  switch (q) {
    case QualityFlag::kValid:
      return "valid";
    case QualityFlag::kMissing:
      return "missing";
    case QualityFlag::kClipped:
      return "clipped";
    case QualityFlag::kSensorFault:
      return "sensor_fault";
    default:
      return "sensor_fault";
  }
}

struct TelemetryFrame {
  uint32_t sequence_no;
  char channel[20];
  double value;
  bool has_value;
  char unit[16];
  char observed_at[32];
  QualityFlag quality;
};

template <size_t Capacity>
class BoundedFrameBuffer {
 public:
  BoundedFrameBuffer() : head_(0), count_(0), dropped_overflow_(0) {}

  void push(const TelemetryFrame& frame) {
    if (count_ == Capacity) {
      head_ = (head_ + 1) % Capacity;
      --count_;
      ++dropped_overflow_;
    }
    const size_t tail = (head_ + count_) % Capacity;
    slots_[tail] = frame;
    ++count_;
  }

  bool peek(TelemetryFrame& out) const {
    if (count_ == 0) return false;
    out = slots_[head_];
    return true;
  }

  void pop() {
    if (count_ == 0) return;
    head_ = (head_ + 1) % Capacity;
    --count_;
  }

  size_t size() const { return count_; }
  uint32_t dropped_overflow() const { return dropped_overflow_; }

 private:
  TelemetryFrame slots_[Capacity];
  size_t head_;
  size_t count_;
  uint32_t dropped_overflow_;
};

inline void BuildStableEventId(
    char* out,
    size_t out_len,
    const char* source_id,
    const char* fw_revision,
    const char* channel,
    uint32_t seq) {
  snprintf(
      out,
      out_len,
      "phys-%s-%s-%s-%lu",
      source_id,
      fw_revision,
      channel,
      static_cast<unsigned long>(seq));
}

inline size_t SerializeTelemetryPayload(
    char* out_json,
    size_t out_len,
    const TelemetryFrame& frame,
    const char* source_id,
    const char* machine_id,
    const char* credential,
    const char* fw_revision,
    const char* profile_version) {
  char event_id[72];
  BuildStableEventId(event_id, sizeof(event_id), source_id, fw_revision, frame.channel, frame.sequence_no);

  JsonDocument doc;
  doc["schema_version"] = "1.0";
  doc["event_id"] = event_id;
  doc["source_id"] = source_id;
  doc["machine_id"] = machine_id;
  doc["channel"] = frame.channel;
  if (frame.has_value) {
    doc["value"] = frame.value;
  } else {
    doc["value"] = nullptr;
  }
  doc["unit"] = frame.unit;
  doc["observed_at"] = frame.observed_at;
  doc["quality"] = QualityToString(frame.quality);
  doc["run_scope"] = "live";
  doc["firmware_revision"] = fw_revision;
  doc["profile_version"] = profile_version;
  doc["credential"] = credential;
  return serializeJson(doc, out_json, out_len);
}

}  // namespace dt_fw
