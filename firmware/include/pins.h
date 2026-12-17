// Pin assignment according to the schematic (hardware/gen_schematic.py), in brackets: Wio-E5 pin
#pragma once
#include <Arduino.h>

#define PIN_K1_SET          PA0    // (23) connect, pair 1/2
#define PIN_K1_RESET        PB15   // (5)  disconnect
#define PIN_K2_SET          PB10   // (20) connect, pair 3/6
#define PIN_K2_RESET        PC0    // (13) disconnect
#define PIN_LED_GREEN       PB9    // (25) connected, active HIGH
#define PIN_LED_YELLOW      PB14   // (26) disconnected, active HIGH
#define PIN_RF_1            PA4    // antenna switch in the module
#define PIN_RF_2            PA5
#ifdef CS_UNIVERSAL
#define PIN_VBAT            PB4    // (7)  battery / 2
#define PIN_POE             PB5    // (11) HIGH = PoE present
#endif
