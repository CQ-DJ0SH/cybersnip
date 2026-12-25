// Payloads and timing rules, independent of the hardware (testable on the computer)
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace protocol {

constexpr uint8_t PORT_HEARTBEAT = 1;   // 2 bytes: as short as possible
constexpr uint8_t PORT_STATUS    = 2;   // 7 bytes: after start, command, change of supply
constexpr uint8_t PORT_COMMAND   = 10;

enum State : uint8_t { UNKNOWN = 0, CONNECTED = 1, DISCONNECTED = 2 };
enum StartReason : uint8_t { START_OTHER = 0, START_BUTTON = 1, START_POWER = 2, START_FAULT = 3 };

struct Status {
  State state;
  bool poe;
  bool classC;
  bool selfTest;        // self-test completed after start
  StartReason start;
  uint16_t battery_mV;
  uint8_t version;
  uint16_t interval_min;
  uint16_t reconnect_min;   // minutes until the automatic reconnect, 0 = none pending
};

// DISCONNECT_FOR: disconnect now and reconnect automatically after 1 to 1440 minutes (value)
enum CommandType : uint8_t { NONE = 0, DISCONNECT = 1, CONNECT = 2, DISCONNECT_FOR = 3, SET_INTERVAL = 4, QUERY = 5 };
struct Command { CommandType type; uint16_t value; };

constexpr uint16_t INTERVAL_MIN = 1;
constexpr uint16_t INTERVAL_MAX = 1440;
constexpr uint16_t RECONNECT_MIN = 1;
constexpr uint16_t RECONNECT_MAX = 1440;

size_t heartbeat(const Status &s, uint8_t *buf);
size_t status(const Status &s, uint8_t *buf);
Command parseCommand(uint8_t port, const uint8_t *data, size_t length);

// State after start: always connected. Only exception: the network was disconnected and the device
// crashed (watchdog), but not during the self-test.
State startState(StartReason reason, State previous, bool testInterrupted);

// Minutes left of a timed disconnection, rounded up; 0 once the time is over
uint16_t minutesLeft(uint32_t total_ms, uint32_t elapsed_ms);

// Pause after the nth failed join (n from 1): 1, 2, 4 ... 60 minutes at most
uint32_t joinPause_s(uint32_t attempt);
// Interval with +-5 % jitter so that many devices do not transmit at the same time
uint32_t pause_ms(uint16_t interval_min, uint32_t random);

enum LinkAction : uint8_t { LINK_OK, CHECK_LINK, REJOIN };
// silent = number of uplinks since the last reply from the network
LinkAction linkAction(uint32_t silent);

}
