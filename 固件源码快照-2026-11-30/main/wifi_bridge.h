#ifndef __WIFI_BRIDGE_H__
#define __WIFI_BRIDGE_H__

/*
 * Tiny HTTP server so the PC dashboard keeps working when the USB cable is gone.
 *
 *   GET /api/telemetry                     -> same JSON as the serial bridge
 *   GET /api/control?action=forward&speed=100&seconds=3
 *
 * The server only starts once the station is connected. On start it logs
 *   DFY_IP 192.168.1.xxx
 * so the dashboard can learn the address while the USB cable is still plugged.
 */
class WifiBridge {
public:
    static void Start();
};

#endif  // __WIFI_BRIDGE_H__
