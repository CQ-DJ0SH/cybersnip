// Flash layout of the STM32WLE5JC (256 KB, pages of 2 KB)
//   0x08000000  bootloader   16 KB
//   0x08004000  firmware    116 KB (+ 2 KB unused)
//   0x08021800  download    116 KB, followed by the install mark (2 KB)
//   0x0803F000  settings      4 KB (storage.cpp)
// platformio.ini must match: board_build.flash_offset and board_upload.maximum_size.
#pragma once
#include <stdint.h>

constexpr uint32_t LAYOUT_PAGE    = 0x800;
constexpr uint32_t BOOT_SIZE      = 0x4000;
constexpr uint32_t APP_START      = 0x08000000 + BOOT_SIZE;
constexpr uint32_t SLOT_SIZE      = 0x1D800;
constexpr uint32_t DOWNLOAD_START = APP_START + SLOT_SIZE;
constexpr uint32_t IMAGE_MAX      = SLOT_SIZE - LAYOUT_PAGE;
constexpr uint32_t MARK_ADDRESS   = DOWNLOAD_START + IMAGE_MAX;
static_assert(MARK_ADDRESS + LAYOUT_PAGE == 0x08000000 + 256 * 1024 - 2 * LAYOUT_PAGE, "layout does not add up");
