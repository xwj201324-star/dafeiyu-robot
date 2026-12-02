#ifndef __SERIAL_BRIDGE_H__
#define __SERIAL_BRIDGE_H__

#include <cstddef>

/*
 * Serial bridge: a tiny JSON-over-USB-Serial-JTAG bridge for the PC dashboard.
 *
 *   PC  -> device :  {"action":"forward","speed":60,"seconds":3} + "\n"
 *   device -> PC  :  {"status":"Listening","uptime":123,"mem":45.2,
 *                     "rssi":-55,"pwm_l":0,"pwm_r":0} + "\n"   (every 500 ms)
 *
 * The dashboard ignores every other log line, so normal ESP_LOG output is fine.
 */
class SerialBridge {
public:
    static void Start();
};

// Shared telemetry JSON builder (also used by wifi_bridge.cc).
// Writes one JSON object WITHOUT trailing newline into out.
void DfyTelemetryJson(char* out, size_t len);

// Record a move so the telemetry reports the real pwm until it expires.
// Must be called by every command path (serial AND wifi).
void DfyNoteMove(const char* action, int speed, int seconds);

// ---------------------------------------------------------------- 语音唤醒授权
// 由 PC 端 /api/wake 下发。**未授权时唤醒词照样在本地跑，但事件被丢弃**：
// 不建会话、不出声、不动状态 —— 从外面看就是"没听见"。
//
// 命令（串口一行 JSON，WiFi 走同名接口）：
//   {"type":"wake","enabled":1,"timeout":1200}   → 授权 1200 秒
//   {"type":"wake","enabled":0}                  → 立刻收回
//   {"type":"wake","now":1}                      → 叫醒一次（不改授权状态）
//   {"type":"standby"}                           → 一键待机（不改授权状态）
void DfyWakeSet(bool enabled, int timeout_s);
void DfyWakeInvokeNow();
void DfyStandbyNow();
void DfyCancelStandby();    // 来了唤醒就解除待机锁
bool DfyIsForceIdle();      // 状态变化回调用它判断"该不该把聆听/说话踢回待机"
bool DfyWakeEnabled();      // application.cc 用它拦唤醒词
int DfyWakeRemainSec();     // 遥测里的 wkr

// 音量：{"type":"volume","value":0..100}（WiFi 走 /api/volume?value=N）
// 实际调的是 AudioCodec::SetOutputVolume()，它会顺手存 NVS（键 output_volume），
// 所以掉电重启也记得 —— 不需要我们再存一份。
void DfySetVolume(int value);

// WiFi 信号强度缓存（2026-12-02 修"指令延迟 90ms"）。
// esp_wifi_sta_get_ap_info() 实测要几十毫秒，以前每次生成遥测都调它 ——
// 遥测每 0.5 秒一次、页面又每秒轮询，等于一直在为"看一眼信号强度"付钱。
// 现在由 wifi_bridge 的后台循环每 2 秒刷一次，生成 JSON 时直接读缓存。
void DfyUpdateRssi(int rssi);

#endif  // __SERIAL_BRIDGE_H__
