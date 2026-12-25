// Identity of one device: DevEUI, JoinEUI and AppKey. It is stored in a flash page of its own,
// outside the firmware image, and written once in production (tools/series_flash.py). The firmware
// image is therefore the same for all devices, and an update over LoRaWAN does not touch the keys.
// Independent of the hardware (testable on the computer).
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace identity {

// Record at the start of the identity page, 48 bytes:
//    0  "CSID"
//    4  format (2, little-endian) = 1, reserved (2) = 0
//    8  DevEUI (8, as printed: most significant byte first); all zero = unique number of the chip
//   16  JoinEUI (8, most significant byte first)
//   24  AppKey (16)
//   40  CRC-32 of bytes 0 to 39 (little-endian)
//   44  reserved (4) = 0
constexpr size_t LENGTH = 48;
constexpr uint16_t FORMAT = 1;

struct Identity {
  uint64_t devEui;    // 0 = use the unique number of the chip
  uint64_t joinEui;
  uint8_t appKey[16];
};

// Reads the record. False if the page is empty, damaged or of an unknown format.
bool read(const uint8_t *page, Identity &out);

}
