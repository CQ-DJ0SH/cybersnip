// Firmware update over LoRaWAN: download area in flash and restart into the bootloader
#pragma once
#include <Arduino.h>
#include "ota.h"

namespace update {
void handle(const uint8_t *d, size_t n);    // downlink on ota::PORT
bool reportDue();                           // the next uplink should be an update report
bool receiving();
bool ready();                               // an image has been accepted and waits for the restart
size_t report(uint8_t *buf);
void reported();                            // call after each report sent
}
