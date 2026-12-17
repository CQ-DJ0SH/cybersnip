// Power-fail-safe storage: records are written in turn to two flash pages.
// A page is erased only once the newest record is in the other one.
#pragma once
#include <stddef.h>
#include <stdint.h>

struct FlashAccess {
  virtual const uint8_t *address(uint32_t offset) = 0;
  virtual bool erase(uint8_t page) = 0;                                   // page 0 or 1
  virtual bool write(uint32_t offset, const uint8_t *d, size_t n) = 0;    // n is a multiple of 8
};

class RingLog {
 public:
  static constexpr uint32_t PAGE = 2048, RECORD = 64, DATA = RECORD - 8, SLOTS = 2 * PAGE / RECORD;
  explicit RingLog(FlashAccess &f) : flash(f) {}
  bool read(uint8_t data[DATA]);          // read the newest valid record
  bool store(const uint8_t data[DATA]);

 private:
  FlashAccess &flash;
  int findNewest(uint32_t &sequence);
  bool isEmpty(uint32_t slot);
};
