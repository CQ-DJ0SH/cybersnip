// LoRaWAN 1.0.4, EU868, OTAA. Class A on battery power, class C with PoE.
#pragma once
#include <Arduino.h>

namespace radio_link {
struct Reception { bool received; bool more; uint8_t port; uint8_t data[256]; size_t length; };

bool begin();
bool join();                     // one attempt
bool joined();
void leave();
void classC(bool on);
bool isClassC();
// Transmits and waits for the receive windows in deep sleep
bool send(uint8_t port, const uint8_t *d, size_t n, bool checkLink, Reception &e);
bool readClassC(Reception &e);
uint32_t lockout_ms();           // remaining time according to the duty cycle
uint32_t silent();               // uplinks since the last reply from the network
void sleep();                    // put the radio to sleep
}
