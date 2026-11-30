#include "serial_bridge.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/usb_serial_jtag.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_wifi.h"

#include "application.h"
#include "device_state.h"
#include "robot_motor.h"

static const char* TAG = "SerialBridge";

static int s_pwm_l = 0;
static int s_pwm_r = 0;
static int64_t s_move_until_us = 0;

// ---------------------------------------------------------------- telemetry
void DfyTelemetryJson(char* out, size_t len) {
    const char* status = "Standby";
    const char* emotion = "neutral";

    switch (Application::GetInstance().GetDeviceState()) {
        case kDeviceStateListening:
            status = "Listening";
            emotion = "neutral";
            break;
        case kDeviceStateSpeaking:
            status = "Speaking";
            emotion = "happy";
            break;
        case kDeviceStateConnecting:
            status = "Thinking";
            emotion = "thinking";
            break;
        case kDeviceStateIdle:
            status = "Standby";
            emotion = "happy";
            break;
        case kDeviceStateWifiConfiguring:
            status = "WifiConfig";
            emotion = "sleepy";
            break;
        // 下面这些以前漏了，全落到 default 被误报成 Standby（2026-11-30 修）
        case kDeviceStateStarting:
            status = "Starting";
            emotion = "sleepy";
            break;
        case kDeviceStateActivating:
            status = "Activating";
            emotion = "neutral";
            break;
        case kDeviceStateUpgrading:
            status = "Upgrading";
            emotion = "neutral";
            break;
        case kDeviceStateAudioTesting:
            status = "AudioTest";
            emotion = "neutral";
            break;
        case kDeviceStateFatalError:
            status = "FatalError";
            emotion = "sad";
            break;
        default:
            break;
    }

    // motor pwm: report the commanded value until the move timer expires
    int64_t now = esp_timer_get_time();
    int pwm_l = (now < s_move_until_us) ? s_pwm_l : 0;
    int pwm_r = (now < s_move_until_us) ? s_pwm_r : 0;

    // heap usage
    float mem_pct = 0.0f;
    size_t total = heap_caps_get_total_size(MALLOC_CAP_8BIT);
    if (total > 0) {
        size_t free_b = heap_caps_get_free_size(MALLOC_CAP_8BIT);
        mem_pct = 100.0f * (1.0f - (float)free_b / (float)total);
    }

    // wifi rssi
    int rssi = 0;
    wifi_ap_record_t ap = {};
    if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
        rssi = ap.rssi;
    }

    uint32_t uptime_s = (uint32_t)(now / 1000000LL);

    snprintf(out, len,
             "{\"status\":\"%s\",\"emotion\":\"%s\",\"uptime\":%u,\"mem\":%.1f,"
             "\"rssi\":%d,\"pwm_l\":%d,\"pwm_r\":%d}",
             status, emotion, (unsigned)uptime_s, mem_pct, rssi, pwm_l, pwm_r);
}

static void EmitTelemetry() {
    static char json[192];
    DfyTelemetryJson(json, sizeof(json));
    printf("%s\n", json);
    fflush(stdout);
}

// ---------------------------------------------------------------- command
void DfyNoteMove(const char* action, int speed, int seconds) {
    if (strcmp(action, "stop") == 0) {
        s_pwm_l = 0;
        s_pwm_r = 0;
        s_move_until_us = 0;
    } else {
        s_pwm_l = speed;
        s_pwm_r = speed;
        s_move_until_us = esp_timer_get_time() + (int64_t)seconds * 1000000LL;
    }
}

static void HandleCommand(const char* line) {
    const char* p = strstr(line, "\"action\"");
    if (p == nullptr) {
        return;
    }
    const char* colon = strchr(p, ':');
    if (colon == nullptr) {
        return;
    }
    p = colon + 1;

    char action[16] = {0};
    int n = 0;
    while (*p == ' ' || *p == '"') p++;
    while (*p != 0 && *p != '"' && *p != ',' && *p != '}' && n < (int)sizeof(action) - 1) {
        action[n++] = *p++;
    }
    if (n == 0) {
        return;
    }

    int speed = 60;
    int seconds = 3;

    const char* sp = strstr(line, "\"speed\"");
    if (sp != nullptr) {
        sp = strchr(sp, ':');
        if (sp != nullptr) speed = atoi(sp + 1);
    }
    const char* sd = strstr(line, "\"seconds\"");
    if (sd != nullptr) {
        sd = strchr(sd, ':');
        if (sd != nullptr) seconds = atoi(sd + 1);
    }
    if (speed < 0) speed = 0;
    if (speed > 100) speed = 100;
    if (seconds < 1) seconds = 1;
    if (seconds > 5) seconds = 5;

    if (g_robot_motor == nullptr) {
        ESP_LOGW(TAG, "no motor instance yet, dropped: %s", action);
        return;
    }

    g_robot_motor->BridgeCommand(action, speed, seconds);
    DfyNoteMove(action, speed, seconds);
    ESP_LOGI(TAG, "cmd=%s speed=%d sec=%d", action, speed, seconds);
}

// ---------------------------------------------------------------- task
static void BridgeTask(void* arg) {
    usb_serial_jtag_driver_config_t cfg = {};
    cfg.tx_buffer_size = 256;
    cfg.rx_buffer_size = 512;
    esp_err_t err = usb_serial_jtag_driver_install(&cfg);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_LOGW(TAG, "usj driver install failed: %s", esp_err_to_name(err));
    }
    ESP_LOGI(TAG, "serial bridge ready (USB-Serial-JTAG)");

    static char line[192];
    int n = 0;
    int64_t next_emit = esp_timer_get_time();

    while (true) {
        uint8_t buf[64];
        int r = usb_serial_jtag_read_bytes(buf, sizeof(buf), pdMS_TO_TICKS(50));
        for (int i = 0; i < r; i++) {
            char c = (char)buf[i];
            if (c == '\r') {
                continue;
            }
            if (c == '\n') {
                line[n] = 0;
                if (n > 0) {
                    HandleCommand(line);
                }
                n = 0;
            } else if (n < (int)sizeof(line) - 1) {
                line[n++] = c;
            } else {
                n = 0;  // overflow: drop the line
            }
        }

        int64_t now = esp_timer_get_time();
        if (now >= next_emit) {
            next_emit = now + 500000LL;
            EmitTelemetry();
        }
    }
}

void SerialBridge::Start() {
    xTaskCreate(BridgeTask, "serial_bridge", 4096, nullptr, 3, nullptr);
}
