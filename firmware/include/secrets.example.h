// Copy to include/secrets.h or create it with tools/generate_keys.py.
// secrets.h is listed in .gitignore and must not be published.
#pragma once
#include <stdint.h>

// 0 = use the unique DevEUI of the chip (printed by the debug build)
static const uint64_t DEV_EUI  = 0x0000000000000000ULL;
static const uint64_t JOIN_EUI = 0x0000000000000000ULL;

// A separate key for each device
static const uint8_t APP_KEY[16] = {0};

// Key that authenticates firmware updates over LoRaWAN (tools/ota_update.py reads it from here).
// All zero = updates over LoRaWAN are switched off.
static const uint8_t UPDATE_KEY[32] = {0};
