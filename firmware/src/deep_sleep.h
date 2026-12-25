// Deep sleep (Stop 2) with RTC wake-up. The Arduino clock millis() stays correct during sleep.
#pragma once
#include <Arduino.h>

namespace deep_sleep {
void begin();
// Sleeps for at most ms milliseconds. Ends early if:
//   wakeOnRadio = the radio reports the end of transmission or reception
//   *abort      = is set by an interrupt routine (or nullptr)
void sleepFor(uint32_t ms, bool wakeOnRadio = false, volatile bool *abort = nullptr);
// Short pause with the CPU halted, independent of the RTC
void idleFor(uint32_t ms);
// Markers that survive a reset but not a battery change
void setMarker(bool on);
bool marker();
void saveState(uint8_t z);
uint8_t savedState();            // 0 if nothing valid is stored
void saveReconnect(uint16_t minutes);
uint16_t savedReconnect();       // 0 if nothing valid is stored
void setKeepState(bool on);      // restart for a firmware update: keep the switching state
bool keepState();
}
