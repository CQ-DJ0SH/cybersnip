#include "protocol.h"

namespace protocol {

static uint8_t encodeFlags(const Status &s) {
  return (uint8_t)(s.state | (s.poe ? 0x04 : 0) | (s.classC ? 0x08 : 0) |
                   (s.selfTest ? 0x10 : 0) | (s.start << 5) | (s.reconnect_min ? 0x80 : 0));
}

// 10 mV steps from 1.20 V, i.e. 1.20 to 3.75 V in one byte
static uint8_t encodeVoltage(uint16_t mV) {
  if (mV <= 1200) return 0;
  uint32_t w = (mV - 1200u + 5u) / 10u;
  return w > 255 ? 255 : (uint8_t)w;
}

size_t heartbeat(const Status &s, uint8_t *b) {
  b[0] = encodeFlags(s);
  b[1] = encodeVoltage(s.battery_mV);
  return 2;
}

size_t status(const Status &s, uint8_t *b) {
  heartbeat(s, b);
  b[2] = s.version;
  b[3] = (uint8_t)(s.interval_min >> 8);
  b[4] = (uint8_t)s.interval_min;
  b[5] = (uint8_t)(s.reconnect_min >> 8);
  b[6] = (uint8_t)s.reconnect_min;
  return 7;
}

Command parseCommand(uint8_t port, const uint8_t *d, size_t n) {
  const Command none = {NONE, 0};
  if (port != PORT_COMMAND || n == 0) return none;
  if (d[0] == SET_INTERVAL) {
    if (n != 3) return none;
    uint16_t w = (uint16_t)((d[1] << 8) | d[2]);
    if (w < INTERVAL_MIN || w > INTERVAL_MAX) return none;
    return {SET_INTERVAL, w};
  }
  if (d[0] == DISCONNECT_FOR) {
    if (n != 3) return none;
    uint16_t w = (uint16_t)((d[1] << 8) | d[2]);
    if (w < RECONNECT_MIN || w > RECONNECT_MAX) return none;
    return {DISCONNECT_FOR, w};
  }
  if (n != 1) return none;
  if (d[0] == DISCONNECT || d[0] == CONNECT || d[0] == QUERY) return {(CommandType)d[0], 0};
  return none;
}

State startState(StartReason reason, State previous, bool testInterrupted) {
  return reason == START_FAULT && previous == DISCONNECTED && !testInterrupted ? DISCONNECTED : CONNECTED;
}

uint16_t minutesLeft(uint32_t total_ms, uint32_t elapsed_ms) {
  if (elapsed_ms >= total_ms) return 0;
  return (uint16_t)((total_ms - elapsed_ms + 59999u) / 60000u);
}

uint32_t joinPause_s(uint32_t attempt) {
  if (attempt > 6) return 3600;
  uint32_t p = 60u << (attempt ? attempt - 1 : 0);
  return p > 3600 ? 3600 : p;
}

uint32_t pause_ms(uint16_t min, uint32_t random) {
  uint32_t ms = min * 60000u;
  return ms - ms / 20 + random % (ms / 10 + 1);
}

LinkAction linkAction(uint32_t silent) {
  if (silent >= 48) return REJOIN;
  if (silent >= 24 && silent % 4 == 0) return CHECK_LINK;
  return LINK_OK;
}

}
