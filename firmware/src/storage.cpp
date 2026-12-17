#include "storage.h"
#include <Arduino.h>
#include "config.h"
#include "protocol.h"
#include "ring_log.h"

static constexpr uint32_t BASE = FLASH_BASE + 256 * 1024 - 2 * RingLog::PAGE;
static_assert(FLASH_PAGE_SIZE == RingLog::PAGE, "page size mismatch");

struct ChipFlash : FlashAccess {
  const uint8_t *address(uint32_t o) override { return (const uint8_t *)(BASE + o); }
  bool erase(uint8_t s) override {
    FLASH_EraseInitTypeDef e = {};
    e.TypeErase = FLASH_TYPEERASE_PAGES;
    e.Page = (BASE - FLASH_BASE) / FLASH_PAGE_SIZE + s;
    e.NbPages = 1;
    uint32_t error;
    HAL_FLASH_Unlock();
    bool ok = HAL_FLASHEx_Erase(&e, &error) == HAL_OK;
    HAL_FLASH_Lock();
    return ok;
  }
  bool write(uint32_t o, const uint8_t *d, size_t n) override {
    bool ok = true;
    HAL_FLASH_Unlock();
    __HAL_FLASH_CLEAR_FLAG(FLASH_FLAG_ALL_ERRORS);
    for (size_t i = 0; ok && i < n; i += 8) {
      uint64_t w;
      memcpy(&w, d + i, 8);
      ok = HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, BASE + o + i, w) == HAL_OK;
    }
    HAL_FLASH_Lock();
    return ok;
  }
};

// A double word whose write was interrupted raises an ECC error as NMI when read.
// Acknowledge it; the checksum then rejects the record.
extern "C" void NMI_Handler(void) {
  if (FLASH->ECCR & FLASH_ECCR_ECCD) FLASH->ECCR |= FLASH_ECCR_ECCD;
}

static ChipFlash chip;
static RingLog ring(chip);
static struct Data {
  uint16_t interval;
  uint8_t lorawan[32];
} data;
static_assert(sizeof(Data) <= RingLog::DATA, "record too large");

static void save() {
  uint8_t d[RingLog::DATA] = {0};
  memcpy(d, &data, sizeof data);
  ring.store(d);
}

namespace storage {

void begin() {
  uint8_t d[RingLog::DATA];
  if (ring.read(d)) memcpy(&data, d, sizeof data);
  if (data.interval < protocol::INTERVAL_MIN || data.interval > protocol::INTERVAL_MAX)
    data.interval = HEARTBEAT_MIN;
}
uint16_t interval() { return data.interval; }
void interval(uint16_t m) {
  if (m == data.interval) return;
  data.interval = m;
  save();
}
void readLorawan(uint8_t *buf, size_t n) {
  memset(buf, 0, n);
  if (n <= sizeof data.lorawan) memcpy(buf, data.lorawan, n);
}
void writeLorawan(uint8_t *buf, size_t n) {
  if (n > sizeof data.lorawan || !memcmp(data.lorawan, buf, n)) return;
  memcpy(data.lorawan, buf, n);
  save();
}

}
