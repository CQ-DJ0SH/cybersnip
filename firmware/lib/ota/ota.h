// Firmware update over LoRaWAN, independent of the hardware (testable on the computer).
// The device asks for one fragment per uplink, the server answers with that fragment.
// The complete image is checked (CRC-32 and HMAC-SHA-256 with the update key of the device)
// before it is marked for installation by the bootloader.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace ota {

constexpr uint8_t PORT = 11;

// Downlinks, first byte
constexpr uint8_t START = 1;   // size(4) crc32(4) version(2) variant(1) fragment size(1) tag(16), big-endian
constexpr uint8_t DATA  = 2;   // index(2) data
constexpr uint8_t ABORT = 3;
constexpr size_t START_LENGTH = 29;
constexpr size_t TAG_LENGTH = 16;

// Uplink: 01, state << 4 | error, target version(2), next fragment(2)
constexpr size_t REPORT_LENGTH = 6;

enum State : uint8_t { IDLE = 0, RECEIVING = 1, READY = 2, FAILED = 3 };
enum Error : uint8_t { ERR_NONE = 0, ERR_FORMAT = 1, ERR_TOO_LARGE = 2, ERR_VARIANT = 3, ERR_VERSION = 4, ERR_CHECKSUM = 5,
                       ERR_SIGNATURE = 6, ERR_WRITE = 7, ERR_TIMEOUT = 8, ERR_ABORTED = 9, ERR_TOO_MANY = 10 };

constexpr uint32_t STALL_LIMIT = 30;   // requests without progress before giving up
constexpr uint32_t START_LIMIT = 20;   // new transfers accepted between two resets (protects the flash)

// Install mark, written behind the download area once an image has been accepted. The bootloader
// copies the image when it finds a valid mark.
struct Mark { uint32_t magic, size, crc, check; };
constexpr uint32_t MARK_MAGIC = 0x43534E50;
inline Mark mark(uint32_t size, uint32_t crc) { return {MARK_MAGIC, size, crc, ~(size ^ crc)}; }
inline bool valid(const Mark &m, uint32_t maxSize) {
  return m.magic == MARK_MAGIC && m.size != 0 && m.size <= maxSize && m.check == ~(m.size ^ m.crc);
}

// Download area in flash
struct Slot {
  virtual bool erase(uint32_t size) = 0;                                  // also removes an install mark
  virtual bool write(uint32_t offset, const uint8_t *d, size_t n) = 0;    // n is a multiple of 8
  virtual const uint8_t *data() = 0;
  virtual bool markForInstall(uint32_t size, uint32_t crc) = 0;
};

struct Config {
  uint16_t version;      // running firmware
  uint8_t variant;       // hardware variant of the running firmware
  uint32_t maxSize;
  const uint8_t *key;    // update key, 32 bytes; all zero = updates switched off
};

class Receiver {
 public:
  Receiver(Slot &s, const Config &c) : slot(s), cfg(c) {}
  // Handles a downlink on PORT. Returns true if a report should be sent.
  bool handle(const uint8_t *d, size_t n);
  size_t report(uint8_t buf[REPORT_LENGTH]) const;
  // Call after each report sent while receiving; progress = a new fragment arrived since the last report
  void reported(bool progress);
  State state() const { return st; }
  Error error() const { return err; }
  uint16_t next() const { return nextIndex; }
  uint16_t fragments() const { return count; }

 private:
  Slot &slot;
  const Config cfg;
  State st = IDLE;
  Error err = ERR_NONE;
  uint32_t size = 0, crc = 0;
  uint16_t version = 0, nextIndex = 0, count = 0;
  uint8_t fragment = 0;
  uint8_t head[12] = {0}, tag[TAG_LENGTH] = {0};
  uint32_t stalled = 0, starts = 0;

  bool fail(Error e) { st = FAILED; err = e; return true; }
  bool start(const uint8_t *d, size_t n);
  bool data(const uint8_t *d, size_t n);
  bool finish();
};

}
