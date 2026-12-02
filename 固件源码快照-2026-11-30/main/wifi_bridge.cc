#include "wifi_bridge.h"

#include <cstdlib>
#include <cstring>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"

#include "robot_motor.h"
#include "remote_page.h"
#include "serial_bridge.h"

static const char* TAG = "WifiBridge";

static httpd_handle_t s_server = nullptr;
static char s_last_ip[16] = {0};

static esp_err_t TelemetryHandler(httpd_req_t* req) {
    static char json[256];
    DfyTelemetryJson(json, sizeof(json));
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t ControlHandler(httpd_req_t* req) {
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
    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
    DfyStandbyNow();
    ESP_LOGI(TAG, "http standby");
    return httpd_resp_send(req, "{\"ok\":true}", HTTPD_RESP_USE_STRLEN);
}

static esp_err_t VolumeHandler(httpd_req_t* req) {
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
            // ★ 强制关省电（2026-12-02 修"手机打不开板载页面"）：
            // 固件在空闲时会自己切到 LOW_POWER / MAX_MODEM（省电，音频那套要低延迟时再切回
            // PERFORMANCE）。可一旦进了 modem sleep，板子的 TCP/ARP 应答会被拖到秒级，
            // 实测表现是：电脑 curl 它的页面超时 8 秒、ARP 表里连它都没有 ——
            // 现象看着像"手机和板子不在一个网络"，其实是它在打瞌睡。
            // 只要 HTTP 服务在跑就每 2 秒把它拽回 WIFI_PS_NONE。
            // 代价是多耗几十毫安；换来的是"随时打得开页面"，这笔账在遥控器上必须这么算。
            esp_wifi_set_ps(WIFI_PS_NONE);
            // re-log the IP every 10 s so a late-connecting dashboard still finds us
            if (tick % 5 == 0) {
                LogIpOnce();
            }
        }
        tick++;
        vTaskDelay(pdMS_TO_TICKS(2000));
    }
}

void WifiBridge::Start() {
    xTaskCreate(BridgeTask, "wifi_bridge", 4096, nullptr, 4, nullptr);
}
