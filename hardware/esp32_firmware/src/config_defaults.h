#pragma once

// Compile-safe default configuration for firmware verification builds.
// To deploy to a physical ESP32, copy config.h.example -> config.h and pass -DDT_USE_LOCAL_CONFIG.

#ifndef DT_WIFI_SSID
#define DT_WIFI_SSID "DEMO_LOCAL_WIFI_SSID"
#endif

#ifndef DT_WIFI_PASSWORD
#define DT_WIFI_PASSWORD "DEMO_LOCAL_WIFI_PASSWORD"
#endif

#ifndef DT_MQTT_BROKER_HOST
#define DT_MQTT_BROKER_HOST "127.0.0.1"
#endif

#ifndef DT_MQTT_BROKER_PORT
#define DT_MQTT_BROKER_PORT 1883
#endif

#ifndef DT_SOURCE_ID
#define DT_SOURCE_ID "esp32-bench-01"
#endif

#ifndef DT_MACHINE_ID
#define DT_MACHINE_ID "machine-esp32-bench-01"
#endif

#ifndef DT_SOURCE_CREDENTIAL
#define DT_SOURCE_CREDENTIAL "DEMO_BUILD_PLACEHOLDER_CREDENTIAL"
#endif

#ifndef DT_FIRMWARE_REVISION
#define DT_FIRMWARE_REVISION "esp32-fw-v1.0.0"
#endif

#ifndef DT_PROFILE_VERSION
#define DT_PROFILE_VERSION "1.0.0"
#endif

#ifndef DT_ENABLE_TEMPERATURE
#define DT_ENABLE_TEMPERATURE 1
#endif

#ifndef DT_ENABLE_VIBRATION
#define DT_ENABLE_VIBRATION 1
#endif

#ifndef DT_ENABLE_PRESSURE
#define DT_ENABLE_PRESSURE 1
#endif

#ifndef DT_ENABLE_CURRENT
#define DT_ENABLE_CURRENT 1
#endif

#ifndef DT_ENABLE_RPM
#define DT_ENABLE_RPM 1
#endif
