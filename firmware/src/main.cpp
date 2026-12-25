// cybersnip: disconnects a CAT7 cable on a LoRaWAN command.
// Sequence: start -> self-test -> connected (stays disconnected after a crash) -> join -> heartbeat and deep sleep in turn.
// If the radio network fails, the last switching state is kept.
#include <Arduino.h>
#include <IWatchdog.h>
#include "config.h"
#include "radio_link.h"
#include "device.h"
#include "deep_sleep.h"
#include "storage.h"
#include "update.h"

using namespace protocol;

#ifndef CS_DEBUG
// Without UART the Arduino core links no output function, but the C library requires one
extern "C" int _write(int, char *, int n) { return n; }
#endif

static bool selfTestDone = false;
static bool radioReady = false;
static uint32_t attempts = 0;
static bool statusDue = true;      // send the next uplink as a full status

// Timed disconnection: reconnect automatically once the time is over
static bool timerOn = false;
static uint32_t timerStart = 0, timer_ms = 0;

static uint16_t reconnectLeft() { return timerOn ? minutesLeft(timer_ms, millis() - timerStart) : 0; }
static void startTimer(uint16_t minutes) {
  timerOn = true;
  timerStart = millis();
  timer_ms = minutes * 60000UL;
  deep_sleep::saveReconnect(minutes);
}
static void stopTimer() {
  timerOn = false;
  deep_sleep::saveReconnect(0);
}

// Use the watchdog only if the option byte pauses it in Stop mode. Otherwise the device
// would have to wake up every few seconds (see README).
static void startWatchdog() {
  if (!(FLASH->OPTR & FLASH_OPTR_IWDG_STOP)) IWatchdog.begin(WATCHDOG_S * 1000000UL);
}
static void feedWatchdog() { if (IWatchdog.isEnabled()) IWatchdog.reload(); }

// Executes a command; true if a reply should be sent
static bool execute(const radio_link::Reception &e) {
  if (!e.received) return false;
  if (e.port == ota::PORT) { update::handle(e.data, e.length); return false; }
  const Command b = parseCommand(e.port, e.data, e.length);
#ifdef CS_DEBUG
  Serial.printf("Command: %u (%u)\n", b.type, b.value);
#endif
  switch (b.type) {
    case DISCONNECT:   stopTimer(); device::disconnect(); device::flashState(); return true;
    case CONNECT:      stopTimer(); device::connect(); device::flashState(); return true;
    case DISCONNECT_FOR:
      startTimer(b.value);               // noted first, so it also holds if a crash occurs while switching
      device::disconnect();
      device::flashState();
      return true;
    case SET_INTERVAL: storage::interval(b.value); return true;
    case QUERY:        return true;
    default:           return false;
  }
}

// Waits in the most economical state possible. Also ends on a PoE change or a class C command.
static void waitFor(uint32_t ms) {
  if (timerOn) {
    // Wake up in time for the reconnect and note the remaining minutes in case of a crash
    const uint32_t elapsed = millis() - timerStart;
    const uint32_t left = elapsed < timer_ms ? timer_ms - elapsed : 0;
    if (left < ms) ms = left;
    deep_sleep::saveReconnect(reconnectLeft());
  }
  if (!radio_link::isClassC()) {
    if (radioReady) radio_link::sleep();
    deep_sleep::sleepFor(ms, false, &device::poeChanged);
    return;
  }
  const uint32_t t = millis();
  radio_link::Reception e;
  while (millis() - t < ms && !device::poeChanged) {
    feedWatchdog();
    if (radio_link::readClassC(e)) {
      if (execute(e)) { statusDue = true; return; }
      if (update::reportDue()) return;
    }
    HAL_PWR_EnterSLEEPMode(PWR_MAINREGULATOR_ON, PWR_SLEEPENTRY_WFI);
  }
}

// Restarts into the bootloader, which installs the downloaded image. The switching state and a
// timed disconnection are kept: the new firmware starts without self-test.
static void installUpdate() {
  if (timerOn) deep_sleep::saveReconnect(reconnectLeft());
  deep_sleep::setKeepState(true);
  NVIC_SystemReset();
}

// One uplink. Returns true if the next one should follow immediately
static bool report() {
  static uint8_t sequence = 0;
  const Status s = {device::state(), device::poe(), radio_link::isClassC(), selfTestDone, device::startReason(),
                    device::battery_mV(), FW_VERSION, storage::interval(), reconnectLeft()};
  uint8_t buf[8];
  // During a firmware update the device asks for the next fragment instead of sending heartbeats
  const bool updating = update::reportDue();
  const size_t n = updating ? update::report(buf) : statusDue ? status(s, buf) : heartbeat(s, buf);
  const uint8_t port = updating ? ota::PORT : statusDue ? PORT_STATUS : PORT_HEARTBEAT;
  radio_link::Reception e;
  const bool sent = radio_link::send(port, buf, n, linkAction(radio_link::silent()) == CHECK_LINK, e);
  if (updating && update::ready()) installUpdate();
  if (!sent) return false;             // radio error: retry only after the interval to save the battery
  if (updating) update::reported();
  const bool reply = execute(e);
  statusDue = updating ? statusDue || reply : reply;
#ifdef CS_DEBUG
  if (updating) Serial.printf("Update: state %u, next fragment %u\n", buf[1] >> 4, (buf[4] << 8) | buf[5]);
#endif
  if (update::receiving()) return true;
  // Send a reply or fetch further pending commands, at most five times in a row
  if ((statusDue || update::reportDue() || e.more) && ++sequence < 5) return true;
  sequence = 0;
  return false;
}

void setup() {
#ifdef CS_DEBUG
  Serial.begin(115200);
#endif
  deep_sleep::begin();
  device::begin();
  startWatchdog();
  selfTestDone = device::selfTest();     // connected afterwards (exception: see startState)
  // Still disconnected after a crash: continue a timed disconnection with the minutes noted last
  const uint16_t left = deep_sleep::savedReconnect();
  if (left && device::state() != CONNECTED) startTimer(left);
  else stopTimer();
  storage::begin();
#ifdef CS_DEBUG
  Serial.printf("\ncybersnip v%u, start %u, self-test %u, %u mV\n", FW_VERSION, device::startReason(), selfTestDone,
                device::battery_mV());
#endif
}

void loop() {
  feedWatchdog();
  if (timerOn && millis() - timerStart >= timer_ms) {
    stopTimer();
    device::connect();
    device::flashState();
    statusDue = true;
  }
  if (device::poeChanged) {
    deep_sleep::idleFor(50);                  // debounce
    device::poeChanged = false;
    statusDue = true;
  }
  if (!radioReady && !(radioReady = radio_link::begin())) {
    waitFor(10 * 60000UL);
    return;
  }
  if (!radio_link::joined()) {
    if (!radio_link::join()) {
      const uint32_t pause = joinPause_s(++attempts) * 1000;
      waitFor(max(pause - pause / 10 + (uint32_t)rand() % (pause / 5), radio_link::lockout_ms()));
      return;
    }
    attempts = 0;
    statusDue = true;
  }
  radio_link::classC(device::poe());
  const uint32_t lock = radio_link::lockout_ms();
  if (lock) { waitFor(lock + 10); return; }

  const bool again = report();
  if (linkAction(radio_link::silent()) == REJOIN) { radio_link::leave(); return; }
  if (!again) waitFor(pause_ms(storage::interval(), (uint32_t)rand()));
}
