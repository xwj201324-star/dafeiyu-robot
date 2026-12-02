#include "serial_bridge.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/usb_serial_jtag.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"

#include "application.h"
#include "device_state.h"
#include "robot_motor.h"

static const char* TAG = "SerialBridge";

// ---------------------------------------------------------------- 复位原因
// 这台板子今天连续出现过几次"自己重启"，每次都只能靠 uptime 归零猜到，
// 而"归零"这件事有五六种原因（掉电、看门狗、panic、软件复位…），猜错就会
// 去修错的地方（2026-12-01 就误判过一次：其实是 task_wdt，被我当成掉电）。
// ESP32 芯片自己记着上次复位的原因，开机读一次带进遥测就行 —— 免费、无副作用。
static const char* s_reset_reason = "UNKNOWN";

static const char* ResetReasonName(esp_reset_reason_t r) {
    switch (r) {
        case ESP_RST_POWERON:  return "POWERON";    // 刚刚上电/按了电源开关
        case ESP_RST_EXT:      return "EXT";        // 外部引脚复位（按 RST 键就是这个）
        case ESP_RST_SW:       return "SW";         // 软件主动重启（esp_restart）
        case ESP_RST_PANIC:    return "PANIC";      // 程序崩溃（异常/断言）
        case ESP_RST_INT_WDT:  return "INT_WDT";    // 中断看门狗
        case ESP_RST_TASK_WDT: return "TASK_WDT";   // 任务看门狗（任务卡死）
        case ESP_RST_WDT:      return "WDT";        // 其他看门狗
        case ESP_RST_DEEPSLEEP:return "DEEPSLEEP";
        case ESP_RST_BROWNOUT: return "BROWNOUT";   // 真的欠压
        case ESP_RST_SDIO:     return "SDIO";
        // 注意：ESP_RST_USB 是**枚举常量**不是宏，所以不能用 #ifdef 判断
        // （我今天就在这儿栽了一次：写了 #ifdef ESP_RST_USB，永远不成立，
        //  结果烧完只能看到 "RST11"，还得自己去查枚举表才知道是 USB 复位）
        case ESP_RST_USB:      return "USB";        // USB 外设触发的复位（烧录后常见）
        default: break;
    }
    // 没见过的原因别只说 UNKNOWN —— 带上数字，下次查 IDF 文档就知道是什么
    static char buf[16];
    snprintf(buf, sizeof(buf), "RST%d", (int)r);
    return buf;
}

static int s_pwm_l = 0;
static int s_pwm_r = 0;
static int64_t s_move_until_us = 0;
// 信号强度缓存：wifi_bridge 后台每 2 秒刷新一次（见 serial_bridge.h 的说明）
static volatile int s_rssi_cache = 0;

void DfyUpdateRssi(int rssi) {
    s_rssi_cache = rssi;
}

// ---------------------------------------------------------------- 语音唤醒授权
// 设计决定（2026-12-01，改之前先读这段）：
//
//  * **不写 NVS**。板子一复位就回到"未授权"（fail-closed）。
//    为什么故意的：授权状态要是掉电后还留着，半夜在客厅掉电复位一次，
//    第二天起床它又能被任何人叫醒 —— 那正是这套功能要解决的问题本身。
//    复位后由 PC 端自动补发（后端每 2 秒看一眼），体验上无感。
//    顺带还避开了"正在写 NVS 时掉电"这种真能把 flash 写坏的情况。
//
//  * **不动 AFE 的 wakenet**，只在 application.cc 里丢弃唤醒事件。
//    因为固件里有多处会 EnableWakeWordDetection(true)（状态机回 Idle 时会自动开），
//    自己再去 disable 会跟它打架，出现"关了又自己开"的幽灵状态。
//    丢弃事件是行为上唯一可靠的闸门，CPU 的开销本来就在跑。
static portMUX_TYPE s_wake_mux = portMUX_INITIALIZER_UNLOCKED;
static bool s_wake_enabled = false;
static int64_t s_wake_until_us = 0;

void DfyWakeSet(bool enabled, int timeout_s) {
    if (enabled) {
        if (timeout_s < 30) timeout_s = 30;
        if (timeout_s > 7200) timeout_s = 7200;
    }
    portENTER_CRITICAL(&s_wake_mux);
    s_wake_enabled = enabled;
    s_wake_until_us = enabled ? (esp_timer_get_time() + (int64_t)timeout_s * 1000000LL) : 0;
    portEXIT_CRITICAL(&s_wake_mux);
    ESP_LOGI(TAG, "wake gate -> %s%s", enabled ? "ON" : "OFF",
             enabled ? "" : " (谁都叫不醒)");

    // ★ 授权打开时，把唤醒词探测器重新武装一次。
    //
    //   为什么必须在这里做：唤醒词命中后探测器会**自己停**。未授权时我们在
    //   application.cc 里把事件丢掉了，没有人把它重新开起来，于是它就一直停着
    //   —— 这没关系（反正没授权），但**授权一打开就必须马上能用**。
    //
    //   为什么用「连接中 → 待机」这一格，而不是直接调 EnableWakeWordDetection(true)：
    //   2026-12-01 抓串口实测，直接调会把 AFE 搞坏 ——
    //       AFE: Ringbuffer of AFE(FEED) is full ...（刷屏 50 秒）
    //       task_wdt: Task watchdog got triggered. CPU 0: audio_afe
    //   最终看门狗复位（表现像"喊一声板子就重启"）。
    //   而「Idle」这一格是固件每次对话结束后都会走的路径，里面自带
    //   EnableVoiceProcessing(false) + EnableWakeWordDetection(true) 的正确顺序。
    //   代价是屏幕闪一下"连接中"，正好当作"授权已开、它上线了"的反馈。
    if (enabled) {
        Application::GetInstance().Schedule([]() {
            auto& app = Application::GetInstance();
            if (app.GetDeviceState() == kDeviceStateIdle) {
                app.SetDeviceState(kDeviceStateConnecting);
                app.SetDeviceState(kDeviceStateIdle);
            }
        });
    }
}

bool DfyWakeEnabled() {
    bool on = false;
    bool expired = false;
    int64_t now = esp_timer_get_time();
    portENTER_CRITICAL(&s_wake_mux);
    if (s_wake_enabled && s_wake_until_us <= now) {
        s_wake_enabled = false;      // 板子自到期：到点自己关，不依赖电脑
        s_wake_until_us = 0;
        expired = true;
    }
    on = s_wake_enabled;
    portEXIT_CRITICAL(&s_wake_mux);
    if (expired) {
        ESP_LOGI(TAG, "wake gate auto-OFF (timeout)");
    }
    return on;
}

int DfyWakeRemainSec() {
    int left_s = 0;
    int64_t now = esp_timer_get_time();
    portENTER_CRITICAL(&s_wake_mux);
    if (s_wake_enabled && s_wake_until_us > now) {
        left_s = (int)((s_wake_until_us - now) / 1000000LL);
    }
    portEXIT_CRITICAL(&s_wake_mux);
    return left_s;
}

void DfyWakeInvokeNow() {
    // "叫醒一次"：只有待机时才动作；已经醒着就什么都不做（不打断它说话）
    ESP_LOGI(TAG, "remote wake (once)");
    DfyCancelStandby();               // 唤醒优先于任何待机补压
    Application::GetInstance().Schedule([]() {
        auto& app = Application::GetInstance();
        if (app.GetDeviceState() == kDeviceStateIdle) {
            app.ToggleChatState();
        } else {
            ESP_LOGI(TAG, "remote wake: 已经醒着（state=%d），不动", (int)app.GetDeviceState());
        }
    });
}

// 「一键待机」不能只压一次（2026-12-02 用户实测）：
//   AbortSpeaking 只是让服务端别再推语音；设备在实时聆听模式下会**自动回到聆听**，
//   所以按了待机 → 声音停了 → 它立刻又开始听。用户的原话："他只是停止说话了"。
//   做法：立刻压一次回 Idle，然后用一次性定时器再补压 2 次（700ms/1400ms），
//   把协议那个"自动进聆听"盖过去。定时器回调里只调用 Schedule，不在定时器任务里干活。
static esp_timer_handle_t s_standby_timer = nullptr;
// 待机补压还没做完时，如果来了唤醒，必须立刻作废（否则会把刚起来的会话又摁回待机，
// 表现就是"按过待机以后就喊不醒了"——2026-12-02 用户现场踩到）。
static volatile bool s_standby_pending = false;

static void DfyStandbyPass(int remaining);

void DfyCancelStandby() {
    if (s_standby_pending) {
        s_standby_pending = false;
        ESP_LOGI(TAG, "standby 补压已取消（因为来了唤醒）");
    }
}

static void StandbyTimerCb(void*) {
    Application::GetInstance().Schedule([]() { DfyStandbyPass(1); });
}

static void DfyStandbyPass(int remaining) {
    if (!s_standby_pending) {
        return;                       // 已被唤醒取消，别再摁
    }
    auto& app = Application::GetInstance();
    auto st = app.GetDeviceState();
    if (st == kDeviceStateSpeaking) {
        app.AbortSpeaking(kAbortReasonNone);
    } else if (st == kDeviceStateListening) {
        app.StopListening();
    }
    if (app.GetDeviceState() != kDeviceStateIdle) {
        app.SetDeviceState(kDeviceStateIdle);
    }
    if (remaining > 0) {
        if (s_standby_timer == nullptr) {
            esp_timer_create_args_t args = {};
            args.callback = StandbyTimerCb;
            args.name = "dfy_standby";
            if (esp_timer_create(&args, &s_standby_timer) != ESP_OK) {
                s_standby_pending = false;
                return;
            }
        }
        esp_timer_stop(s_standby_timer);
        esp_timer_start_once(s_standby_timer, 700 * 1000);   // 700ms
    } else {
        s_standby_pending = false;
    }
}

void DfyStandbyNow() {
    ESP_LOGI(TAG, "remote standby");
    s_standby_pending = true;
    Application::GetInstance().Schedule([]() { DfyStandbyPass(2); });
}

// ---------------------------------------------------------------- 音量
// 直接调音频编解码器的音量（ES8311 自己的输出音量），改完会立刻生效，
// 正在说话时也能马上变。SetOutputVolume 内部已经写 NVS，所以重启也记得。
//
// 注意：每次调用都写一次 NVS。前端必须在**松手时**发（change 而不是 input），
// 否则拖一次滑条会写几十次 flash —— 这是能真把 flash 写坏的操作。
void DfySetVolume(int value) {
    if (value < 0) value = 0;
    if (value > 100) value = 100;
    ESP_LOGI(TAG, "remote volume -> %d", value);
    Application::GetInstance().Schedule([value]() {
        auto codec = Board::GetInstance().GetAudioCodec();
        if (codec == nullptr) {
            return;
        }
        if (codec->output_volume() == value) {   // 同值就别写 NVS 了
            return;
        }
        codec->SetOutputVolume(value);
    });
}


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

    // wifi rssi：读后台缓存，不在这里查（esp_wifi_sta_get_ap_info 要几十毫秒）
    int rssi = s_rssi_cache;

    uint32_t uptime_s = (uint32_t)(now / 1000000LL);

    // 当前音量（板子真值，网页显示以它为准）
    int vol = 0;
    {
        auto codec = Board::GetInstance().GetAudioCodec();
        if (codec != nullptr) {
            vol = codec->output_volume();
        }
    }

    // 复位原因只在开机后 20 秒内带出去（看得见就够，不用一直刷）
    if (uptime_s < 20) {
        int n = snprintf(out, len,
                         "{\"status\":\"%s\",\"emotion\":\"%s\",\"uptime\":%u,\"mem\":%.1f,"
                         "\"rssi\":%d,\"pwm_l\":%d,\"pwm_r\":%d,\"wk\":%d,\"wkr\":%d,\"vol\":%d,"
                         "\"rst\":\"%s\"}",
                         status, emotion, (unsigned)uptime_s, mem_pct, rssi, pwm_l, pwm_r,
                         DfyWakeEnabled() ? 1 : 0, DfyWakeRemainSec(), vol, s_reset_reason);
        if (n > 0) {
            return;
        }
    }

    snprintf(out, len,
             "{\"status\":\"%s\",\"emotion\":\"%s\",\"uptime\":%u,\"mem\":%.1f,"
             "\"rssi\":%d,\"pwm_l\":%d,\"pwm_r\":%d,\"wk\":%d,\"wkr\":%d,\"vol\":%d}",
             status, emotion, (unsigned)uptime_s, mem_pct, rssi, pwm_l, pwm_r,
             DfyWakeEnabled() ? 1 : 0, DfyWakeRemainSec(), vol);
}

static void EmitTelemetry() {
    // ★ 没有 USB 主机连着就别打印（2026-12-02 修"拔掉 USB 就反复重启"）：
    //   USB-Serial-JTAG 那头没人接时，往它写会阻塞或空转；这一行每 0.5 秒跑一次，
    //   一旦卡住就把任务看门狗招来（实测 last_rst=INT_WDT，而且只在没插 USB 时复现）。
    //   没插 USB 时遥测走 WiFi（wifi_bridge 的 /api/telemetry），功能一点不少。
    if (!usb_serial_jtag_is_connected()) {
        return;
    }
    static char json[256];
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

// ---------------------------------------------------------------- 极简 JSON 取值
// 整个固件里只用到这几个字段，写个完整的 JSON 解析器不值当（还占 flash）。
static bool JsonStr(const char* line, const char* key, char* out, size_t n) {
    if (out == nullptr || n == 0) return false;
    out[0] = 0;
    char pat[32];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char* p = strstr(line, pat);
    if (p == nullptr) return false;
    p += strlen(pat);
    while (*p == ' ' || *p == ':' || *p == '\t') p++;
    if (*p == '"') p++;
    size_t i = 0;
    while (*p != 0 && *p != '"' && *p != ',' && *p != '}' && i < n - 1) {
        out[i++] = *p++;
    }
    out[i] = 0;
    return i > 0;
}

static bool JsonInt(const char* line, const char* key, int* out) {
    char buf[24];
    if (!JsonStr(line, key, buf, sizeof(buf))) return false;
    *out = atoi(buf);
    return true;
}

static void HandleCommand(const char* line) {
    // 先看 type：唤醒授权 / 待机走这里，遥控指令还是老格式（只有 action）
    char type[16];
    if (JsonStr(line, "type", type, sizeof(type))) {
        if (strcmp(type, "wake") == 0) {
            int now = 0;
            if (JsonInt(line, "now", &now) && now != 0) {
                DfyWakeInvokeNow();
                return;
            }
            int enabled = 0;
            JsonInt(line, "enabled", &enabled);
            int timeout_s = 1200;
            if (!JsonInt(line, "timeout", &timeout_s)) timeout_s = 1200;
            DfyWakeSet(enabled != 0, timeout_s);
            return;
        }
        if (strcmp(type, "standby") == 0) {
            DfyStandbyNow();
            return;
        }
        if (strcmp(type, "volume") == 0) {
            int value = 0;
            if (JsonInt(line, "value", &value)) {
                DfySetVolume(value);
            }
            return;
        }
    }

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
        // ★ 读不到东西时必须让出 CPU（2026-12-02）。
        //   没插 USB 时 read_bytes 可能立刻返回 0（不按 timeout 等待），
        //   这个 while(true) 就会变成满速空转 —— 主循环被饿死、看门狗复位，
        //   表现就是"拔了 USB 板子一直重启"。让出 20ms 一点不影响手感（指令是毫秒级进来的）。
        if (r <= 0) {
            vTaskDelay(pdMS_TO_TICKS(20));
        }
    }
}

void SerialBridge::Start() {
    // 开机第一件事：把这次是"为什么启动的"记下来，塞进遥测带给电脑
    s_reset_reason = ResetReasonName(esp_reset_reason());
    ESP_LOGI(TAG, "boot: reset_reason=%s free_heap=%u",
             s_reset_reason, (unsigned)esp_get_free_heap_size());
    xTaskCreate(BridgeTask, "serial_bridge", 4096, nullptr, 3, nullptr);
}
