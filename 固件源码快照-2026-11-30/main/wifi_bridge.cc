#include "wifi_bridge.h"

#include <cstdlib>
#include <cstring>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"

#include "robot_motor.h"
#include "remote_page.h"
#include "serial_bridge.h"

static const char* TAG = "WifiBridge";

static httpd_handle_t s_server = nullptr;
static char s_last_ip[16] = {0};
// 最近一次"控制类"请求的时间（esp_timer 微秒）。
// 只统计真正要动车的请求（control/wake/standby/volume），**不算遥测轮询** ——
// 否则页面开着就永远算"活跃"，又回到电池带不动那个坑。
static volatile int64_t s_last_ctrl_us = 0;
// 最近一次"任何 HTTP 请求"的时间（含遥测轮询）。
// 2026-12-04 加：板载页开着时每秒轮询一次遥测，如果只认控制请求，
// 那么"隔一会儿按一下"的第一次点击总要先等 PS 唤醒（实测 200~300ms），
// 用户感受就是"离线版延迟特别大"。所以让页面自己的轮询也算"有人在场"，
// 页面关掉 6 秒后自动回到省电档。
static volatile int64_t s_last_req_us = 0;
static volatile bool s_ps_low_latency = false;
static const int64_t PS_HOLD_US = 8LL * 1000000;      // 最后一次控制后保持低延迟 8 秒
static const int64_t PS_REQ_HOLD_US = 6LL * 1000000;  // 最后一次任意请求后保持低延迟 6 秒

static esp_err_t TelemetryHandler(httpd_req_t* req) {
    static char json[256];
    s_last_req_us = esp_timer_get_time();
    DfyTelemetryJson(json, sizeof(json));
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t ControlHandler(httpd_req_t* req) {
    // 有人在开车：立刻切低延迟（等后台 500ms 那一跳就太晚了，第一次点会觉得卡）
    s_last_ctrl_us = esp_timer_get_time();
    s_last_req_us = s_last_ctrl_us;
    if (!s_ps_low_latency) {
        s_ps_low_latency = true;
        esp_wifi_set_ps(WIFI_PS_NONE);
        ESP_LOGI(TAG, "wifi ps -> NONE(收到控制请求，立刻)");
    }
    char query[160] = {0};
    char action[16] = {0};
    char val[24] = {0};
    int speed = 100;
    int seconds = 3;

    if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
        if (httpd_query_key_value(query, "action", val, sizeof(val)) == ESP_OK) {
            strncpy(action, val, sizeof(action) - 1);
        }
        if (httpd_query_key_value(query, "speed", val, sizeof(val)) == ESP_OK) {
            speed = atoi(val);
        }
        if (httpd_query_key_value(query, "seconds", val, sizeof(val)) == ESP_OK) {
            seconds = atoi(val);
        }
    }

    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");

    if (action[0] == 0 || g_robot_motor == nullptr) {
        return httpd_resp_send(req, "{\"ok\":false}", HTTPD_RESP_USE_STRLEN);
    }

    if (speed < 0) speed = 0;
    if (speed > 100) speed = 100;
    if (seconds < 1) seconds = 1;
    if (seconds > 5) seconds = 5;

    g_robot_motor->BridgeCommand(action, speed, seconds);
    DfyNoteMove(action, speed, seconds);
    ESP_LOGI(TAG, "http cmd=%s speed=%d sec=%d", action, speed, seconds);
    return httpd_resp_send(req, "{\"ok\":true}", HTTPD_RESP_USE_STRLEN);
}

static esp_err_t WakeHandler(httpd_req_t* req) {
    s_last_ctrl_us = esp_timer_get_time();
    s_last_req_us = s_last_ctrl_us;
    char query[160] = {0};
    char val[24] = {0};
    int enabled = -1;
    int timeout_s = 1200;
    int now = 0;

    if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
        if (httpd_query_key_value(query, "now", val, sizeof(val)) == ESP_OK) now = atoi(val);
        if (httpd_query_key_value(query, "enabled", val, sizeof(val)) == ESP_OK) enabled = atoi(val);
        if (httpd_query_key_value(query, "timeout", val, sizeof(val)) == ESP_OK) timeout_s = atoi(val);
    }

    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");

    if (now != 0) {
        DfyWakeInvokeNow();
    } else if (enabled >= 0) {
        DfyWakeSet(enabled != 0, timeout_s);
    } else {
        return httpd_resp_send(req, "{\"ok\":false}", HTTPD_RESP_USE_STRLEN);
    }
    ESP_LOGI(TAG, "http wake now=%d enabled=%d timeout=%d", now, enabled, timeout_s);
    return httpd_resp_send(req, "{\"ok\":true}", HTTPD_RESP_USE_STRLEN);
}

static esp_err_t StandbyHandler(httpd_req_t* req) {
    s_last_ctrl_us = esp_timer_get_time();
    s_last_req_us = s_last_ctrl_us;
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    DfyStandbyNow();
    ESP_LOGI(TAG, "http standby");
    return httpd_resp_send(req, "{\"ok\":true}", HTTPD_RESP_USE_STRLEN);
}

static esp_err_t VolumeHandler(httpd_req_t* req) {
    s_last_ctrl_us = esp_timer_get_time();
    s_last_req_us = s_last_ctrl_us;
    char query[96] = {0};
    char val[16] = {0};
    int value = -1;

    if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
        if (httpd_query_key_value(query, "value", val, sizeof(val)) == ESP_OK) {
            value = atoi(val);
        }
    }

    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");

    if (value < 0) {
        return httpd_resp_send(req, "{\"ok\":false}", HTTPD_RESP_USE_STRLEN);
    }
    DfySetVolume(value);
    ESP_LOGI(TAG, "http volume=%d", value);
    return httpd_resp_send(req, "{\"ok\":true}", HTTPD_RESP_USE_STRLEN);
}

static esp_err_t PageHandler(httpd_req_t* req) {
    // 板载遥控页面：电脑关机时用手机打开 http://<板子IP>/ 就能开车。
    // 页面是从 flash 里直接发的（不占内存），所以电脑不在也能用。
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    return httpd_resp_send(req, kRemotePageHtml, HTTPD_RESP_USE_STRLEN);
}

static bool StaConnected() {
    wifi_ap_record_t ap = {};
    return esp_wifi_sta_get_ap_info(&ap) == ESP_OK;
}

static void LogIpOnce() {
    esp_netif_t* nif = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    if (nif == nullptr) {
        return;
    }
    esp_netif_ip_info_t ip = {};
    if (esp_netif_get_ip_info(nif, &ip) != ESP_OK || ip.ip.addr == 0) {
        return;
    }
    char buf[16];
    snprintf(buf, sizeof(buf), IPSTR, IP2STR(&ip.ip));
    if (strcmp(buf, s_last_ip) != 0) {
        strncpy(s_last_ip, buf, sizeof(s_last_ip) - 1);
        // This line is how the dashboard learns the address while USB is plugged in
        ESP_LOGI(TAG, "DFY_IP %s", buf);
    }
}

static void StartServer() {
    if (s_server != nullptr || !StaConnected()) {
        return;
    }
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.server_port = 80;
    cfg.lru_purge_enable = true;
    // ★ 开 keep-alive（2026-12-02，治"指令延迟 90ms"）：
    //   实测页面每条控制指令往返 85~98ms，而 ping 只有 7ms —— 差的那 80ms 不在网线上，
    //   而是"每次新建 TCP 连接 + 小响应体等延迟 ACK"（Nagle 的经典症状）。
    //   开着 keep-alive，浏览器复用同一条连接，后续请求省掉握手和这个等待。
    //   顺手把连接数放宽，避免旧连接把槽位占满（默认 7 个）。
    cfg.keep_alive_enable = true;
    cfg.max_open_sockets = 7;
    if (httpd_start(&s_server, &cfg) != ESP_OK) {
        ESP_LOGE(TAG, "httpd start failed");
        return;
    }
    httpd_uri_t page = {};
    page.uri = "/";
    page.method = HTTP_GET;
    page.handler = PageHandler;
    httpd_register_uri_handler(s_server, &page);

    httpd_uri_t page2 = {};
    page2.uri = "/remote";
    page2.method = HTTP_GET;
    page2.handler = PageHandler;
    httpd_register_uri_handler(s_server, &page2);

    httpd_uri_t telemetry = {};
    telemetry.uri = "/api/telemetry";
    telemetry.method = HTTP_GET;
    telemetry.handler = TelemetryHandler;
    httpd_register_uri_handler(s_server, &telemetry);

    httpd_uri_t control = {};
    control.uri = "/api/control";
    control.method = HTTP_GET;
    control.handler = ControlHandler;
    httpd_register_uri_handler(s_server, &control);

    // 语音唤醒授权（V1.1）：路径和后端 _board_send 里按 type 拼出来的一致
    httpd_uri_t wake = {};
    wake.uri = "/api/wake";
    wake.method = HTTP_GET;
    wake.handler = WakeHandler;
    httpd_register_uri_handler(s_server, &wake);

    httpd_uri_t standby = {};
    standby.uri = "/api/standby";
    standby.method = HTTP_GET;
    standby.handler = StandbyHandler;
    httpd_register_uri_handler(s_server, &standby);

    httpd_uri_t volume = {};
    volume.uri = "/api/volume";
    volume.method = HTTP_GET;
    volume.handler = VolumeHandler;
    httpd_register_uri_handler(s_server, &volume);

    ESP_LOGI(TAG, "http server on :80");
    // 关掉 WiFi 省电：默认 PS_MIN_MODEM 会给下行包带来 100~300ms 抖动，
    // 摇杆的手感全靠这个。代价是多耗几十毫安。
    esp_wifi_set_ps(WIFI_PS_NONE);
    ESP_LOGI(TAG, "wifi power save off (low latency mode)");
    LogIpOnce();
}

static void BridgeTask(void* arg) {
    int tick = 0;
    while (true) {
        StartServer();
        if (s_server != nullptr) {
            // ★ 省电策略（2026-12-02 最终版，三种档位的取舍全在这段注释里）：
            //
            //   固件空闲时会自己切 LOW_POWER(MAX_MODEM) —— 那时板子连 ARP 都不答，
            //   页面 8 秒超时、看起来像"手机和板子不在同一网络"（手册 T15）。
            //   MIN_MODEM 能应答但**下行有 100~300ms 抖动**（原代码注释就写了
            //   "摇杆的手感全靠关省电"），开车时手感立刻变差。
            //   而一直 NONE 又把发射电流尖峰拉满，电池供电下 8 分钟崩 4 次。
            //
            //   所以按"有没有人在开车"动态切：
            //     最近 8 秒内有控制类请求（control/wake/standby/volume）→ NONE（低延迟）
            //     否则 → MIN_MODEM（省电，但页面仍然打得开）
            //   注意：**遥测轮询不算活跃**，否则页面开着就永远停在 NONE，又回到电池崩那个坑。
            //   注意：遥测轮询算"页面还开着"（6 秒窗口），控制请求算"有人在开车"（8 秒窗口）。
            //   页面关掉 6 秒后自动回 MIN_MODEM，避免一直 NONE 把电池拉崩。
            const int64_t now_us = esp_timer_get_time();
            bool want_low = (now_us - s_last_ctrl_us) < PS_HOLD_US
                            || (now_us - s_last_req_us) < PS_REQ_HOLD_US;
            if (want_low != s_ps_low_latency) {
                s_ps_low_latency = want_low;
                esp_wifi_set_ps(want_low ? WIFI_PS_NONE : WIFI_PS_MIN_MODEM);
                ESP_LOGI(TAG, "wifi ps -> %s", want_low ? "NONE(低延迟/开车中)" : "MIN_MODEM(省电)");
            }
            // re-log the IP every 10 s so a late-connecting dashboard still finds us
            if (tick % 20 == 0) {
                LogIpOnce();
            }
        }
        tick++;
        // 每 2 秒刷新一次信号强度缓存（这个调用本身要几十毫秒，不能每个请求都做）
        if (s_server != nullptr && (tick % 4 == 0)) {
            wifi_ap_record_t ap = {};
            if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
                DfyUpdateRssi(ap.rssi);
            }
        }
        // 500ms 一跳：控制请求进来后最多半秒就切到低延迟，手感不会察觉
        vTaskDelay(pdMS_TO_TICKS(500));
    }
}

void WifiBridge::Start() {
    xTaskCreate(BridgeTask, "wifi_bridge", 4096, nullptr, 4, nullptr);
}
