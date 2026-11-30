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

#endif  // __SERIAL_BRIDGE_H__
