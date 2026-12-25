#include "ota.h"
#include <string.h>
#include "sha256.h"

namespace ota {

static uint32_t be32(const uint8_t *d) {
  return ((uint32_t)d[0] << 24) | ((uint32_t)d[1] << 16) | ((uint32_t)d[2] << 8) | d[3];
}

bool Receiver::handle(const uint8_t *d, size_t n) {
  if (n == 0) return false;
  switch (d[0]) {
    case START: return start(d, n);
    case DATA:  return data(d, n);
    case ABORT:
      if (n != 1) return false;
      if (st == RECEIVING) fail(ERR_ABORTED);
      return true;
    default: return false;
  }
}

bool Receiver::start(const uint8_t *d, size_t n) {
  if (n != START_LENGTH) return false;
  // The same START again (server did not see our report): keep what has already arrived
  if (st == RECEIVING && !memcmp(head, d + 1, sizeof head) && !memcmp(tag, d + 13, TAG_LENGTH)) return true;
  if (st == READY) return true;          // an image is waiting for the restart

  version = (uint16_t)((d[9] << 8) | d[10]);
  nextIndex = 0;
  count = 0;
  const uint32_t newSize = be32(d + 1);
  const uint8_t frag = d[12];
  if (frag < 8 || frag > 240 || frag % 8 != 0 || newSize == 0) return fail(ERR_FORMAT);
  if (newSize > cfg.maxSize) return fail(ERR_TOO_LARGE);
  if (d[11] != cfg.variant) return fail(ERR_VARIANT);
  if (version <= cfg.version) return fail(ERR_VERSION);    // no return to older firmware
  if ((newSize + frag - 1) / frag > 0xFFFF) return fail(ERR_FORMAT);
  uint8_t any = 0;
  for (size_t i = 0; i < 32; i++) any |= cfg.key[i];
  if (!any) return fail(ERR_SIGNATURE);
  if (++starts > START_LIMIT) return fail(ERR_TOO_MANY);

  size = newSize;
  crc = be32(d + 5);
  fragment = frag;
  count = (uint16_t)((size + frag - 1) / frag);
  memcpy(head, d + 1, sizeof head);
  memcpy(tag, d + 13, TAG_LENGTH);
  stalled = 0;
  if (!slot.erase(size)) return fail(ERR_WRITE);
  st = RECEIVING;
  err = ERR_NONE;
  return true;
}

bool Receiver::data(const uint8_t *d, size_t n) {
  if (st != RECEIVING || n < 4) return false;
  const uint16_t index = (uint16_t)((d[1] << 8) | d[2]);
  const uint32_t offset = (uint32_t)index * fragment;
  const size_t length = n - 3;
  // Anything but the fragment asked for is ignored; the next report asks again
  if (index != nextIndex) return true;
  const size_t expected = size - offset < fragment ? size - offset : fragment;
  if (length != expected) return true;

  uint8_t padded[240];
  memset(padded, 0xFF, sizeof padded);
  memcpy(padded, d + 3, length);
  if (!slot.write(offset, padded, (length + 7) & ~(size_t)7)) return fail(ERR_WRITE);
  if (memcmp(slot.data() + offset, d + 3, length)) return fail(ERR_WRITE);
  nextIndex++;
  stalled = 0;
  return nextIndex == count ? finish() : true;
}

bool Receiver::finish() {
  if (crc32(slot.data(), size) != crc) return fail(ERR_CHECKSUM);
  Hmac mac(cfg.key, 32);
  mac.update(head, sizeof head);
  mac.update(slot.data(), size);
  uint8_t full[32];
  mac.finish(full);
  uint8_t diff = 0;
  for (size_t i = 0; i < TAG_LENGTH; i++) diff |= full[i] ^ tag[i];
  if (diff) return fail(ERR_SIGNATURE);
  if (!slot.markForInstall(size, crc)) return fail(ERR_WRITE);
  st = READY;
  return true;
}

size_t Receiver::report(uint8_t buf[REPORT_LENGTH]) const {
  buf[0] = 1;
  buf[1] = (uint8_t)((st << 4) | err);
  buf[2] = (uint8_t)(version >> 8);
  buf[3] = (uint8_t)version;
  buf[4] = (uint8_t)(nextIndex >> 8);
  buf[5] = (uint8_t)nextIndex;
  return REPORT_LENGTH;
}

void Receiver::reported(bool progress) {
  if (st != RECEIVING) return;
  if (progress) stalled = 0;
  else if (++stalled >= STALL_LIMIT) fail(ERR_TIMEOUT);
}

}
