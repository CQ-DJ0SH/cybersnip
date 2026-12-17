# cybersnip firmware

Firmware for the Wio-E5 (STM32WLE5JC), a PlatformIO project for VSCodium.
Status: compiles, logic tested, **not yet run on real hardware**.

## Setup

1. Open the `firmware` folder in VSCodium (extension "PlatformIO IDE").
2. Run `python3 tools/generate_keys.py` to create `include/secrets.h` with a random AppKey. Existing files are not overwritten.
   Every device needs its own key. Never publish this file.
3. During the first build, PlatformIO downloads the compiler and libraries (about 2 GB).

| Environment | Purpose |
|---|---|
| `battery` | battery version Rev. 1.0, lowest consumption |
| `battery_debug` | as above, with messages via UART (J3, 115200 baud) |
| `universal` | Rev. 2.0 draft with PoE detection |
| `test` | logic tests on the computer: `pio test -e test` |

## First flash (ST-LINK on J3)

The module ships with AT firmware and read protection. Using STM32CubeProgrammer, remove the read protection once
(RDP to AA, **permanently erases the factory firmware**), then make the watchdog pause during sleep:

    STM32_Programmer_CLI -c port=SWD mode=UR -ob RDP=0xAA
    STM32_Programmer_CLI -c port=SWD mode=UR -ob IWDG_STOP=0

Without the second setting the firmware leaves the watchdog off, because it would otherwise have to wake the device constantly.
Turn the read protection back on before use; otherwise the AppKey can be read out via J3.

## LoRaWAN server

OTAA, LoRaWAN 1.0.4, EU868. DevEUI: taken from the chip, printed by `battery_debug`. JoinEUI: 0.
Class A; Class C for the PoE assembly. Decoder for ChirpStack and The Things Stack: `tools/decoder.js`.

| Port | Direction | Contents |
|---|---|---|
| 1 | uplink | heartbeat, 2 bytes: state, battery voltage |
| 2 | uplink | status, 5 bytes: additionally version, interval |
| 10 | downlink | `01` disconnect, `02` connect, `03 hh ll` interval in minutes (1–1440), `04` request status |

On battery power, a command arrives only after the next heartbeat (default: 15 minutes).

## Behaviour

- **After every reset the network is connected**, also after a battery change and even if it was disconnected before.
  Only exception: after a crash (watchdog reset) a disconnected network stays disconnected. In all other cases the server
  has to disconnect the segment again. It recognises the restart by the status message on port 2 (state, start reason).
- **Self-test** after reset button, power-on or flashing: both LEDs on, both off, relays disconnect (yellow), relays
  connect (green). The network is disconnected for about 0.3 s, after which the devices renegotiate the link.
  The board has no feedback from the relay contacts: the test can be heard and seen, but the firmware does not measure the result.
- The test is skipped after a watchdog reset, if the voltage is too low or if the previous test was interrupted.
- If the radio network fails, the last switching state is kept.

## Saving energy

- Deep sleep (Stop 2) between heartbeats, while transmitting and between receive windows, with its own RTC wake-up
- Heartbeat of only 2 bytes, unconfirmed; data rate and power controlled by the network (ADR)
- Power amplifier tuned for 16 dBm instead of 22 dBm (output still to be measured)
- Join attempts at increasing intervals, up to 60 minutes
- No permanently lit LED, flash written only when joining or changing the interval, unused pins analog

`python3 tools/battery_life.py` estimates the battery life. The assumptions are listed in the script.

## To be checked on hardware

1. Sleep current (target: a few µA) and transmit current
2. Output power and range with the tuned amplifier
3. Join, downlink in both receive windows, timing accuracy after deep sleep
4. Relays and LEDs in the self-test, also at 2.4 V
