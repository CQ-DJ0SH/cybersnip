// cybersnip bootloader. Starts the firmware; installs a downloaded image first if the firmware
// has marked one (see lib/ota). It does not touch relays or LEDs.
// A power failure while copying is harmless: the mark is removed last, so the copy is repeated.
#include <Arduino.h>
#include "flash_pages.h"
#include "layout.h"
#include "ota.h"
#include "sha256.h"

static const ota::Mark &mark = *(const ota::Mark *)MARK_ADDRESS;
static const uint8_t *const download = (const uint8_t *)DOWNLOAD_START;

// A double word whose write was interrupted raises an ECC error as NMI when read
extern "C" void NMI_Handler(void) {
  if (FLASH->ECCR & FLASH_ECCR_ECCD) FLASH->ECCR |= FLASH_ECCR_ECCD;
}

static bool firmwarePresent() {
  const uint32_t *v = (const uint32_t *)APP_START;
  return v[0] > 0x20000000 && v[0] <= 0x20010000 && (v[1] & 1) && v[1] >= APP_START && v[1] < APP_START + IMAGE_MAX;
}

__attribute__((naked, noreturn)) static void start(uint32_t, uint32_t) {
  __asm volatile("msr msp, r0\n bx r1");
}

// Runs before the Arduino core sets up clocks and peripherals (.preinit_array comes before all
// constructors): in the normal case the firmware starts from the state after reset, including the
// reset flags it evaluates.
static void early() {
  if (ota::valid(mark, IMAGE_MAX) || !firmwarePresent()) return;
  const uint32_t *v = (const uint32_t *)APP_START;
  SCB->VTOR = APP_START;
  start(v[0], v[1]);
}
__attribute__((section(".preinit_array"), used)) static void (*const preinit)(void) = early;

static bool copy(uint32_t size) {
  const uint32_t pages = (size + LAYOUT_PAGE - 1) / LAYOUT_PAGE;
  return flash::erase(APP_START, pages) && flash::write(APP_START, download, (size + 7) & ~7u) &&
         !memcmp((const void *)APP_START, download, size);
}

void setup() {
  if (ota::valid(mark, IMAGE_MAX)) {
    const bool intact = ota::crc32(download, mark.size) == mark.crc;
    bool done = !intact;                 // a damaged download is discarded, the old firmware stays
    for (int i = 0; !done && i < 3; i++) done = copy(mark.size);
    if (done && flash::erase(MARK_ADDRESS, 1)) NVIC_SystemReset();
  }
  // No firmware, or the flash cannot be written: switch off until the next reset
  HAL_PWREx_EnterSHUTDOWNMode();
}

void loop() {}
