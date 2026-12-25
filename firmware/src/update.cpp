#include "update.h"
#include "config.h"
#include "flash_pages.h"
#include "layout.h"
#include "secrets.h"

static_assert(FLASH_PAGE_SIZE == LAYOUT_PAGE, "page size mismatch");

struct FlashSlot : ota::Slot {
  bool erase(uint32_t size) override {
    return flash::erase(MARK_ADDRESS, 1) && flash::erase(DOWNLOAD_START, (size + LAYOUT_PAGE - 1) / LAYOUT_PAGE);
  }
  bool write(uint32_t offset, const uint8_t *d, size_t n) override { return flash::write(DOWNLOAD_START + offset, d, n); }
  const uint8_t *data() override { return (const uint8_t *)DOWNLOAD_START; }
  bool markForInstall(uint32_t size, uint32_t crc) override {
    const ota::Mark m = ota::mark(size, crc);
    return flash::write(MARK_ADDRESS, (const uint8_t *)&m, sizeof m) && !memcmp((const void *)MARK_ADDRESS, &m, sizeof m);
  }
};

#ifdef CS_UNIVERSAL
static constexpr uint8_t VARIANT = 1;
#else
static constexpr uint8_t VARIANT = 0;
#endif

static FlashSlot slot;
static const ota::Config cfg = {FW_VERSION, VARIANT, IMAGE_MAX, UPDATE_KEY};
static ota::Receiver rx(slot, cfg);
static bool due = false;
static uint16_t seen = 0;

namespace update {

void handle(const uint8_t *d, size_t n) {
  if (rx.handle(d, n)) due = true;
}
bool receiving() { return rx.state() == ota::RECEIVING; }
bool ready() { return rx.state() == ota::READY; }
bool reportDue() { return due || receiving(); }
size_t report(uint8_t *buf) { return rx.report(buf); }
void reported() {
  due = false;
  if (!receiving()) return;
  rx.reported(rx.next() != seen);
  seen = rx.next();
  if (!receiving()) due = true;          // given up: tell the server once
}

}
