#pragma once
#include <stdint.h>

#define FW_VERSION          1

// Response time versus battery life: on battery power, commands arrive only after the next
// heartbeat. Adjustable by downlink from 1 to 1440 minutes.
#define HEARTBEAT_MIN       15

#define PULSE_MS            10     // coil pulse according to the schematic
#define RELAY_MIN_MV        2250   // below this a 3 V relay no longer switches reliably
#define TEST_LED_MS         300    // self-test: LED indication
#define TEST_DISCONNECT_MS  300    // self-test: duration of the disconnection
#define LED_FLASH_MS        20     // brief indication after switching

#define WATCHDOG_S          30
