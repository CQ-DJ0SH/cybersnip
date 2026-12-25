#include "ring_log.h"
#include <string.h>

// Layout: 4 bytes sequence number, 56 bytes data, 4 bytes CRC32
static uint32_t crc32(const uint8_t *d, size_t n) {
  uint32_t c = 0xFFFFFFFFu;
  while (n--) {
    c ^= *d++;
    for (int i = 0; i < 8; i++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
  }
  return ~c;
}

int RingLog::findNewest(uint32_t &sequence) {
  int best = -1;
  for (uint32_t p = 0; p < SLOTS; p++) {
    const uint8_t *s = flash.address(p * RECORD);
    uint32_t nr, crc;
    memcpy(&nr, s, 4);
    memcpy(&crc, s + RECORD - 4, 4);
    if (nr == 0xFFFFFFFFu || crc != crc32(s, RECORD - 4)) continue;
    if (best < 0 || nr > sequence) { best = (int)p; sequence = nr; }
  }
  return best;
}

bool RingLog::isEmpty(uint32_t slot) {
  const uint8_t *s = flash.address(slot * RECORD);
  for (uint32_t i = 0; i < RECORD; i++) if (s[i] != 0xFF) return false;
  return true;
}

bool RingLog::read(uint8_t data[DATA]) {
  uint32_t nr = 0;
  int p = findNewest(nr);
  if (p < 0) return false;
  memcpy(data, flash.address((uint32_t)p * RECORD) + 4, DATA);
  return true;
}

bool RingLog::store(const uint8_t data[DATA]) {
  uint32_t nr = 0;
  int newestSlot = findNewest(nr);
  uint8_t record[RECORD];
  nr++;
  memcpy(record, &nr, 4);
  memcpy(record + 4, data, DATA);
  uint32_t crc = crc32(record, RECORD - 4);
  memcpy(record + RECORD - 4, &crc, 4);

  const uint32_t perPage = PAGE / RECORD;
  uint32_t p = newestSlot < 0 ? 0 : ((uint32_t)newestSlot + 1) % SLOTS;
  for (uint32_t v = 0; v < SLOTS; v++, p = (p + 1) % SLOTS) {
    if (!isEmpty(p)) {
      // Erase only at the start of a page and never the page holding the newest record
      bool samePage = newestSlot >= 0 && p / perPage == (uint32_t)newestSlot / perPage;
      if (p % perPage != 0 || samePage || !flash.erase((uint8_t)(p / perPage))) continue;
    }
    if (flash.write(p * RECORD, record, RECORD) && !memcmp(flash.address(p * RECORD), record, RECORD)) return true;
  }
  return false;
}
