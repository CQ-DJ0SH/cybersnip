#!/usr/bin/env python3
"""Estimates the battery life. Currents: Wio-E5 datasheet; values marked with * are assumptions."""
import math

SLEEP_uA = 2.1 + 3.0     # module asleep + *leakage currents of the board
TX_mA = 111.0            # datasheet at 22 dBm; likely less at 14 to 16 dBm (conservative estimate)
RX_mA = 6.7
AWAKE_mAs = 6.0 * 0.04   # *CPU: 6 mA for 40 ms per uplink
CAPACITY_mAh = 3000 * 0.8   # *2 x AA lithium in series, 80 % of it usable
RX2_SF = 12              # EU868 default; The Things Network uses SF9

def symbol_s(sf): return 2 ** sf / 125000

def airtime_s(sf, payload):
    pl, de = 13 + payload, 1 if sf >= 11 else 0
    n = 8 + max(math.ceil((8 * pl - 4 * sf + 28 + 16) / (4 * (sf - 2 * de))) * 5, 0)
    return (12.25 + n) * symbol_s(sf)

def years(sf, minutes):
    window = lambda s: 8 * symbol_s(s) + 0.01              # *listening time per receive window
    mAs = airtime_s(sf, 2) * TX_mA + (window(sf) + window(RX2_SF)) * RX_mA + AWAKE_mAs
    mA = mAs / (minutes * 60) + SLEEP_uA / 1000
    return CAPACITY_mAh / mA / 24 / 365.25, mA * 1000

if __name__ == "__main__":
    print("Interval | " + " | ".join(f"SF{sf:<2} ({airtime_s(sf, 2) * 1000:4.0f} ms)" for sf in (7, 9, 12)))
    for m in (1, 5, 15, 30, 60):
        row = []
        for sf in (7, 9, 12):
            y, ua = years(sf, m)
            allowed = airtime_s(sf, 2) / (m * 60) <= 0.01
            row.append(f"{y:5.1f} y, {ua:4.0f} uA" + ("" if allowed else "!"))
        print(f"{m:4d} min | " + " | ".join(row))
    print("! = more than 1 % airtime, the firmware then transmits less often. Figures above 10 years are theoretical.")
