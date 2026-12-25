# cybersnip firmware

Firmware for the Wio-E5 (STM32WLE5JC), a PlatformIO project for VSCodium.
Status: compiles, logic tested, **not yet run on real hardware**.

## Setup

1. Open the `firmware` folder in VSCodium (extension "PlatformIO IDE").
2. Run `python3 tools/generate_keys.py` to create `include/secrets.h` with a random AppKey and a random update key.
   Existing keys are not overwritten; a file from an earlier version only gets the update key added.
   Every device needs its own keys. Never publish this file.
3. During the first build, PlatformIO downloads the compiler and libraries (about 2 GB).

| Environment | Purpose |
|---|---|
| `battery` | battery version Rev. 1.0, lowest consumption |
| `battery_debug` | as above, with messages via UART (J3, 115200 baud) |
| `universal` | Rev. 2.0 draft with PoE detection |
| `bootloader` | starts the firmware and installs images received over LoRaWAN |
| `test` | logic tests on the computer: `pio test -e test` |

## First flash (ST-LINK on J3)

The module ships with AT firmware and read protection. Using STM32CubeProgrammer, remove the read protection once
(RDP to AA, **permanently erases the factory firmware**), then make the watchdog pause during sleep:

    STM32_Programmer_CLI -c port=SWD mode=UR -ob RDP=0xAA
    STM32_Programmer_CLI -c port=SWD mode=UR -ob IWDG_STOP=0

Without the second setting the firmware leaves the watchdog off, because it would otherwise have to wake the device constantly.

Then flash the bootloader once and the firmware after it:

    pio run -e bootloader -t upload
    pio run -e battery -t upload

The firmware no longer starts at the beginning of the flash (layout in `include/layout.h`), so it does not run without
the bootloader. A device flashed with an earlier version needs both steps again.
Turn the read protection back on before use; otherwise the AppKey can be read out via J3.

## LoRaWAN server

OTAA, LoRaWAN 1.0.4, EU868. DevEUI: taken from the chip, printed by `battery_debug`. JoinEUI: 0.
Class A; Class C for the PoE assembly. Decoder for ChirpStack and The Things Stack: `tools/decoder.js`.

| Port | Direction | Contents |
|---|---|---|
| 1 | uplink | heartbeat, 2 bytes: state, battery voltage |
| 2 | uplink | status, 7 bytes: additionally version, interval, minutes until the automatic reconnect |
| 10 | downlink | `01` disconnect, `02` connect, `03 hh ll` disconnect and reconnect automatically after hh ll minutes (1–1440), `04 hh ll` heartbeat interval in minutes (1–1440), `05` request status |
| 11 | both | firmware update, see below |

On battery power, a command arrives only after the next heartbeat (default: 5 minutes).
The status message contains the firmware version (`version` in the decoder, `FW_VERSION` in `include/config.h`).

Bit 7 of the state byte is set while a timed disconnection is running.

## Behaviour

- **After every reset the network is connected**, also after a battery change and even if it was disconnected before.
  Only exception: after a crash (watchdog reset) a disconnected network stays disconnected. In all other cases the server
  has to disconnect the segment again. It recognises the restart by the status message on port 2 (state, start reason).
- **Self-test** after reset button, power-on or flashing: both LEDs on, both off, relays disconnect (yellow), relays
  connect (green). The network is disconnected for about 1 s, after which the devices renegotiate the link.
  The board has no feedback from the relay contacts: the test can be heard and seen, but the firmware does not measure the result.
- The test is skipped after a watchdog reset, if the voltage is too low or if the previous test was interrupted.
- **Timed disconnection (`03 hh ll`):** the device disconnects at once and reconnects by itself when the time is over,
  also without radio contact, and then sends a status message. `01` makes the disconnection permanent, `02` ends it early,
  a new `03` restarts the time. A button or power-on reset ends it (connected, as after every reset). After a watchdog
  reset it continues with the remaining minutes noted before the last sleep, so it can last up to one heartbeat interval longer.
- If the radio network fails, the last switching state is kept.

## Firmware update over LoRaWAN

Status: the transfer logic is tested on the computer, including a complete transfer of the real image between
`tools/ota_update.py` and the receiving code. **The bootloader and the update have not yet run on real hardware.**
Test them on a device you can reach with the ST-LINK before relying on them.

How it works:

1. The server sends `START` on port 11: size, CRC-32, version, variant, fragment size and a 16-byte authentication tag.
2. The device erases the download area and asks for one fragment with each uplink on port 11 (6 bytes: state, error,
   version, number of the next fragment). The server answers with that fragment. Lost messages are simply asked for again.
   Heartbeats pause during the transfer; commands on port 10 are still executed.
3. When the image is complete, the device checks the CRC-32 and the tag (HMAC-SHA-256 over header and image with the
   update key from `secrets.h`). Only then does it mark the image, report `ready` and restart.
4. The bootloader checks the CRC-32 again, copies the image over the firmware and starts it. If the power fails while
   copying, the copy is repeated at the next start.

Downlinks on port 11 (numbers big-endian):

| Bytes | Meaning |
|---|---|
| `01` + 28 bytes | `START`: size (4), CRC-32 (4), version (2), variant (1: 0 = battery, 1 = universal), fragment size (1: multiple of 8, up to 240), authentication tag (16) |
| `02 hh ll` + data | fragment number hh ll, as requested by the device in its last uplink |
| `03` | abort a running update |

Uplink on port 11, 6 bytes: `01`, state (upper 4 bits: 0 idle, 1 receiving, 2 ready, 3 failed) and error (lower 4 bits),
version (2), number of the next fragment (2).

The switching state is kept: a disconnected network stays disconnected through the update, a timed disconnection
continues, and there is no self-test after this restart.

    pio run -e battery
    python3 tools/ota_update.py info .pio/build/battery/firmware.bin --version 5
    python3 tools/ota_update.py chirpstack .pio/build/battery/firmware.bin --version 5 --application <id> --dev-eui <eui>

`--version` must be the `FW_VERSION` of the image. `info` prints the `START` downlink, `answer` the downlink for one
uplink (for other servers), `chirpstack` runs the whole transfer over the MQTT integration of ChirpStack 4 (needs
`paho-mqtt`; this mode has not been tried against a real server).

Limits:

- The device accepts only a higher version than the running one and only its own variant (`battery` or `universal`).
- The image contains the keys from `secrets.h`. Build it with the `secrets.h` of the device it is meant for; the tag is
  made with the same file, so a device rejects an image built for another one. With an all-zero update key, updates
  over LoRaWAN are switched off.
- There is no automatic return to the previous firmware. An image that is accepted but does not work has to be
  replaced with the ST-LINK.
- Size: at most 116 KB. One fragment per uplink: about 1650 fragments of 48 bytes for the current firmware, or about
  400 of 200 bytes (`--fragment 200`, only at data rates DR4 and DR5 and if the server answers in the first receive
  window). The duty cycle sets the pace: roughly 3 hours respectively 40 minutes at SF7, days at SF12 (estimated, not measured).
- Each fragment costs the battery about as much as a heartbeat; 1650 fragments correspond to about 6 days of heartbeats
  at the default interval.
- Not for community networks with a downlink limit such as The Things Network; meant for your own gateway and server.
- The device gives up after 30 requests without a new fragment and after 20 transfers started between two resets.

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
5. Bootloader: start of the firmware, reset flags and start reason; update over LoRaWAN including a power failure while copying

## License

[MIT License](LICENSE). The power amplifier table in `src/radio_link.cpp` is taken from RadioLib (MIT License).
