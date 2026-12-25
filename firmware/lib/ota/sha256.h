// SHA-256 and HMAC-SHA-256 (FIPS 180-4, RFC 2104), independent of the hardware
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace ota {

class Sha256 {
 public:
  Sha256() { reset(); }
  void reset();
  void update(const uint8_t *d, size_t n);
  void finish(uint8_t out[32]);

 private:
  uint32_t h[8];
  uint8_t block[64];
  uint64_t length;
  void compress();
};

class Hmac {
 public:
  Hmac(const uint8_t *key, size_t n);
  void update(const uint8_t *d, size_t n) { inner.update(d, n); }
  void finish(uint8_t out[32]);

 private:
  Sha256 inner;
  uint8_t pad[64];
};

uint32_t crc32(const uint8_t *d, size_t n);

}
