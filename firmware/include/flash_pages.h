// Erasing and writing flash pages, shared by the firmware and the bootloader
#pragma once
#include <Arduino.h>
#include <string.h>

namespace flash {

inline bool erase(uint32_t address, uint32_t pages) {
  FLASH_EraseInitTypeDef e = {};
  e.TypeErase = FLASH_TYPEERASE_PAGES;
  e.Page = (address - FLASH_BASE) / FLASH_PAGE_SIZE;
  e.NbPages = pages;
  uint32_t error;
  HAL_FLASH_Unlock();
  __HAL_FLASH_CLEAR_FLAG(FLASH_FLAG_ALL_ERRORS);
  const bool ok = HAL_FLASHEx_Erase(&e, &error) == HAL_OK;
  HAL_FLASH_Lock();
  return ok;
}

// n is a multiple of 8, the area has been erased
inline bool write(uint32_t address, const uint8_t *d, size_t n) {
  bool ok = true;
  HAL_FLASH_Unlock();
  __HAL_FLASH_CLEAR_FLAG(FLASH_FLAG_ALL_ERRORS);
  for (size_t i = 0; ok && i < n; i += 8) {
    uint64_t w;
    memcpy(&w, d + i, 8);
    ok = HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, address + i, w) == HAL_OK;
  }
  HAL_FLASH_Lock();
  return ok;
}

}
