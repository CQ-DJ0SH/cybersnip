// Persistent data: LoRaWAN counters (DevNonce) and heartbeat interval
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace storage {
void begin();
uint16_t interval();
void interval(uint16_t minutes);
void readLorawan(uint8_t *buf, size_t n);
void writeLorawan(uint8_t *buf, size_t n);
}
