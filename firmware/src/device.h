// Relays, LEDs, voltage measurement, start reason, self-test
#pragma once
#include <Arduino.h>
#include "protocol.h"

namespace device {
void begin();
protocol::StartReason startReason();
void disconnect();
void connect();
protocol::State state();
void flashState();               // briefly shows the state
bool selfTest();                 // establishes the start state; false = test skipped
uint16_t battery_mV();
bool poe();
extern volatile bool poeChanged;
}
