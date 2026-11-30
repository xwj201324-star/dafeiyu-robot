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
