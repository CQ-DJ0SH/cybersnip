#include "identity.h"
#include <string.h>
#include "sha256.h"

namespace identity {

static uint64_t be64(const uint8_t *d) {
  uint64_t v = 0;
  for (int i = 0; i < 8; i++) v = v << 8 | d[i];
  return v;
}

bool read(const uint8_t *page, Identity &out) {
  if (memcmp(page, "CSID", 4) != 0) return false;
  if ((uint16_t)(page[4] | page[5] << 8) != FORMAT) return false;
  const uint32_t crc = (uint32_t)page[40] | (uint32_t)page[41] << 8 | (uint32_t)page[42] << 16 | (uint32_t)page[43] << 24;
  if (ota::crc32(page, 40) != crc) return false;
  out.devEui = be64(page + 8);
  out.joinEui = be64(page + 16);
  memcpy(out.appKey, page + 24, 16);
  return true;
}

}
