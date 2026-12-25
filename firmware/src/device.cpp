#include "device.h"
#include "config.h"
#include "pins.h"
#include "deep_sleep.h"

using namespace protocol;

namespace device {

volatile bool poeChanged = false;
static State current = UNKNOWN;
static StartReason reason = START_OTHER;
static bool keep = false;          // restart for a firmware update

#ifdef CS_UNIVERSAL
static void onPoeChange() { poeChanged = true; }
#endif

static uint32_t supply_mV() {
  analogReadResolution(12);
  uint32_t raw = analogRead(AVREF);
  return raw ? __LL_ADC_CALC_VREFANALOG_VOLTAGE(raw, LL_ADC_RESOLUTION_12B) : 0;
}

uint16_t battery_mV() {
  uint32_t vdd = supply_mV();
#ifdef CS_UNIVERSAL
  return (uint16_t)(2 * vdd * analogRead(PIN_VBAT) / 4095);
#else
  return (uint16_t)vdd;       // module is powered directly by the batteries
#endif
}

bool poe() {
#ifdef CS_UNIVERSAL
  return digitalRead(PIN_POE) == HIGH;
#else
  return false;
#endif
}

void begin() {
  // Order matters: every internal reset also sets the reset pin flag
  if (__HAL_RCC_GET_FLAG(RCC_FLAG_IWDGRST) || __HAL_RCC_GET_FLAG(RCC_FLAG_WWDGRST)) reason = START_FAULT;
  else if (__HAL_RCC_GET_FLAG(RCC_FLAG_SFTRST) || __HAL_RCC_GET_FLAG(RCC_FLAG_OBLRST)) reason = START_OTHER;
  else if (__HAL_RCC_GET_FLAG(RCC_FLAG_BORRST)) reason = START_POWER;
  else if (__HAL_RCC_GET_FLAG(RCC_FLAG_PINRST)) reason = START_BUTTON;
  __HAL_RCC_CLEAR_RESET_FLAGS();
  keep = reason == START_OTHER && deep_sleep::keepState();
  deep_sleep::setKeepState(false);

  for (uint32_t p : {PIN_K1_SET, PIN_K1_RESET, PIN_K2_SET, PIN_K2_RESET, PIN_LED_GREEN, PIN_LED_YELLOW}) {
    digitalWrite(p, LOW);
    pinMode(p, OUTPUT);
    digitalWrite(p, LOW);
  }
  // JTAG pins are active with pull-ups after reset; SWD (PA13/PA14) stays available
  for (uint32_t p : {PA15, PB3, PB4}) pinMode(p, INPUT_ANALOG);
#ifdef CS_UNIVERSAL
  pinMode(PIN_POE, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_POE), onPoeChange, CHANGE);
#endif
}

StartReason startReason() { return reason; }
State state() { return current; }

// Switch one after the other: halves the peak current drawn from the batteries
static void pulse(uint32_t a, uint32_t b, State next) {
  deep_sleep::saveState(next);          // before switching, so it also holds if a crash occurs midway
  bool reliable = supply_mV() >= RELAY_MIN_MV;
  for (uint32_t p : {a, b}) {
    digitalWrite(p, HIGH);
    deep_sleep::idleFor(PULSE_MS);
    digitalWrite(p, LOW);
    deep_sleep::idleFor(5);
  }
  current = reliable ? next : UNKNOWN;
}
void disconnect() { pulse(PIN_K1_RESET, PIN_K2_RESET, DISCONNECTED); }
void connect() { pulse(PIN_K1_SET, PIN_K2_SET, CONNECTED); }

static void light(uint32_t pin, uint32_t ms) {
  digitalWrite(pin, HIGH);
  deep_sleep::idleFor(ms);
  digitalWrite(pin, LOW);
}
void flashState() {
  if (current == CONNECTED) light(PIN_LED_GREEN, LED_FLASH_MS);
  else if (current == DISCONNECTED) light(PIN_LED_YELLOW, LED_FLASH_MS);
}

bool selfTest() {
  // After a firmware update the state is kept as after a crash: disconnected stays disconnected
  if (startState(keep ? START_FAULT : reason, (State)deep_sleep::savedState(), deep_sleep::marker()) == DISCONNECTED) {
    disconnect();                         // repeat the pulse in case the crash happened while switching
    return false;
  }
  // No test after a fault or if the previous test was interrupted (weak battery):
  // otherwise the device could keep disconnecting the network in a loop. It still connects.
  bool ok = reason != START_FAULT && !keep && !deep_sleep::marker() && supply_mV() >= RELAY_MIN_MV;
  if (ok) {
    deep_sleep::setMarker(true);
    digitalWrite(PIN_LED_GREEN, HIGH);
    light(PIN_LED_YELLOW, TEST_LED_MS);
    digitalWrite(PIN_LED_GREEN, LOW);
    deep_sleep::idleFor(TEST_LED_MS);
    disconnect();
    light(PIN_LED_YELLOW, TEST_DISCONNECT_MS);
  }
  connect();
  if (ok) light(PIN_LED_GREEN, TEST_LED_MS);
  deep_sleep::setMarker(false);
  return ok;
}

}
