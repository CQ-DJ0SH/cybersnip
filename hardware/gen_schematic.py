#!/usr/bin/env python3
"""Generates hardware/cybersnip.kicad_sch (KiCad 9) from a netlist in Python.

Usage:  python3 gen_schematic.py
Connections are made with net labels on short stubs; this keeps the schematic
machine-checkable (ERC + netlist export).
"""
import math, re, uuid, os

SYMDIR = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cybersnip.kicad_sch")
NS = uuid.UUID("c1be55a1-0000-4000-8000-000000000001")
_n = [0]
def uid(tag=""):
    _n[0] += 1
    return str(uuid.uuid5(NS, f"{tag}-{_n[0]}"))
ROOT = str(uuid.uuid5(NS, "root"))
POWER = {"GND", "+BATT"}

# ---------------------------------------------------------------- lib symbols
def block(txt, name):
    i = txt.find('(symbol "%s"' % name)
    if i < 0:
        raise KeyError(name)
    d = 0
    for j in range(i, len(txt)):
        if txt[j] == "(":
            d += 1
        elif txt[j] == ")":
            d -= 1
            if d == 0:
                return txt[i:j + 1]

_cache = {}
def libsym(lib_id):
    if lib_id in _cache:
        return _cache[lib_id]
    lib, name = lib_id.split(":")
    if lib == "cybersnip":
        b = PROJECT_SYMS[name]
    else:
        t = open(SYMDIR + lib + ".kicad_sym").read()
        b = block(t, name)
        m = re.search(r'\(extends "([^"]+)"\)', b)
        if m:
            parent = m.group(1)
            pb = block(t, parent)
            pb = pb.replace('(symbol "%s_' % parent, '(symbol "%s_' % name)
            pb = pb.replace('(symbol "%s"' % parent, '(symbol "%s"' % name, 1)
            pb = re.sub(r'\(property "Value" "[^"]*"', '(property "Value" "%s"' % name, pb, count=1)
            b = pb
    pins = {}
    for at_x, at_y, ang, num in re.findall(
            r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)\s*\(length [\d.]+\)(?:\s*\(hide yes\))?\s*\(name "[^"]*".*?\(number "([^"]*)"',
            b, re.S):
        pins[num] = (float(at_x), float(at_y), int(ang))
    emb = b.replace('(symbol "%s"' % name, '(symbol "%s"' % lib_id, 1)
    _cache[lib_id] = (emb, pins)
    return _cache[lib_id]

def _pin(kind, num, name, x, y, ang):
    return (f'(pin {kind} line (at {x} {y} {ang}) (length 2.54) '
            f'(name "{name}" (effects (font (size 1.27 1.27)))) '
            f'(number "{num}" (effects (font (size 1.27 1.27)))))')

def make_wio():
    left = [("1", "VCC", "power_in"), ("17", "RST", "input"), ("3", "PA13/SWDIO", "bidirectional"),
            ("4", "PA14/SWCLK", "bidirectional"), ("8", "PB3/SWO", "bidirectional"),
            ("7", "PB4/ADC", "bidirectional"), ("11", "PB5", "bidirectional"),
            ("10", "PB6/TX1", "bidirectional"), ("9", "PB7/RX1", "bidirectional"),
            ("25", "PB9", "bidirectional"), ("20", "PB10", "bidirectional"),
            ("24", "PB13/BOOT", "bidirectional"), ("26", "PB14", "bidirectional"),
            ("5", "PB15", "bidirectional")]
    right = [("15", "RFIO", "bidirectional"), ("23", "PA0/WKUP", "bidirectional"),
             ("19", "PA2/TX2", "bidirectional"), ("18", "PA3/RX2", "bidirectional"),
             ("21", "PA9", "bidirectional"), ("27", "PA10", "bidirectional"),
             ("6", "PA15", "bidirectional"), ("13", "PC0", "bidirectional"),
             ("12", "PC1", "bidirectional"), ("28", "PB0(float)", "no_connect")]
    p = []
    for i, (num, name, kind) in enumerate(left):
        p.append(_pin(kind, num, name, -17.78, round(16.51 - 2.54 * i, 2), 0))
    for i, (num, name, kind) in enumerate(right):
        p.append(_pin(kind, num, name, 17.78, round(16.51 - 2.54 * i, 2), 180))
    for num, x in zip(("2", "14", "16", "22"), (-7.62, -2.54, 2.54, 7.62)):
        p.append(_pin("power_in", num, "GND", x, -21.59, 90))
    return ('(symbol "Wio-E5" (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n'
            '(property "Reference" "U" (at -15.24 20.32 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
            '(property "Value" "Wio-E5" (at 15.24 20.32 0) (effects (font (size 1.27 1.27)) (justify right)))\n'
            '(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '(property "Datasheet" "https://files.seeedstudio.com/products/317990687/res/LoRa-E5%20module%20datasheet_V1.1.pdf" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '(property "Description" "Seeed Wio-E5 / LoRa-E5 LoRaWAN module, STM32WLE5JC, 28 pads, 12x12 mm" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            '(symbol "Wio-E5_0_1" (rectangle (start -15.24 19.05) (end 15.24 -19.05) (stroke (width 0.254) (type default)) (fill (type background))))\n'
            '(symbol "Wio-E5_1_1"\n' + "\n".join(p) + '))')
WIO_E5 = make_wio()

def make_tq2():
    """Panasonic TQ2SA-L2-3V: graphics of the EC2-3TNU, pin numbers from the Panasonic datasheet ASCTB14E, page 11 (SMD, top view):
    SET coil 1(+)/5(-), RESET coil 10(+)/6(-), COM 3/8, after RESET to 2/9, after SET to 4/7."""
    b = block(open(SYMDIR + "Relay.kicad_sym").read(), "EC2-3TNU").replace("EC2-3TNU", "TQ2SA-L2-3V")
    m = {"1": "1", "12": "5", "6": "10", "7": "6", "4": "3", "5": "4", "3": "2", "9": "8", "8": "7", "10": "9"}
    b, n = re.subn(r'\(number "(\d+)"', lambda k: '(number "%s"' % m[k.group(1)], b)
    assert n == 10, n
    for prop, val in (("Footprint", ""),
                      ("Datasheet", "https://datasheet.octopart.com/TQ2-L2-5V-Panasonic-datasheet-14176074.pdf"),
                      ("Description", "Panasonic TQ2SA-L2-3V, latching signal relay, 2 coils, 2 changeover contacts, SMD, 3 V, 64.3 ohms"),
                      ("ki_fp_filters", "*TQ2SA*")):
        b, n = re.subn(r'\(property "%s" "[^"]*"' % prop, '(property "%s" "%s"' % (prop, val), b)
        assert n == 1, prop
    return b

def make_rj():
    """RJ45 with LEDs: graphics from the KiCad library, LED pins as on Wuerth 634008137521 (anode 9 and 11, cathode 10 and 12)."""
    b = block(open(SYMDIR + "Connector.kicad_sym").read(), "8P8C_LED_Shielded").replace("8P8C_LED_Shielded", "RJ45_LED_634008137521")
    m = {"9": "10", "10": "9", "11": "12", "12": "11"}
    b, n = re.subn(r'\(number "(9|10|11|12)"', lambda k: '(number "%s"' % m[k.group(1)], b)
    assert n == 4, n
    return b

TQ2 = make_tq2()
RJ = make_rj()
PROJECT_SYMS = {"Wio-E5": WIO_E5, "TQ2SA-L2-3V": TQ2, "RJ45_LED_634008137521": RJ}

# ---------------------------------------------------------------- primitives
items = []
used_libs = []
pwr_n = [0]

def rot(x, y, r):
    """Rotate screen coordinates (y downwards) counter-clockwise."""
    c, s = round(math.cos(math.radians(r))), round(math.sin(math.radians(r)))
    return (x * c + y * s, -x * s + y * c)

def f(v):
    return ("%.4f" % v).rstrip("0").rstrip(".")

def wire(x1, y1, x2, y2):
    items.append(f'(wire (pts (xy {f(x1)} {f(y1)}) (xy {f(x2)} {f(y2)})) (stroke (width 0) (type default)) (uuid "{uid("w")}"))')

def label(net, x, y, d):
    ang, just = {(1, 0): (0, "left"), (-1, 0): (180, "right"), (0, -1): (90, "left"), (0, 1): (270, "right")}[d]
    items.append(f'(label "{net}" (at {f(x)} {f(y)} {ang}) (effects (font (size 1.27 1.27)) (justify {just} bottom)) (uuid "{uid("l")}"))')

def noconn(x, y):
    items.append(f'(no_connect (at {f(x)} {f(y)}) (uuid "{uid("nc")}"))')

def text(s, x, y, size=1.5, bold=False):
    s = s.replace("\n", "\\n").replace('"', "'")
    b = " (bold yes)" if bold else ""
    items.append(f'(text "{s}" (exclude_from_sim no) (at {f(x)} {f(y)} 0) (effects (font (size {size} {size}){b}) (justify left top)) (uuid "{uid("t")}"))')

def box(x1, y1, x2, y2, title):
    items.append(f'(rectangle (start {x1} {y1}) (end {x2} {y2}) (stroke (width 0.2) (type dash)) (fill (type none)) (uuid "{uid("b")}"))')
    text(title, x1 + 2, y1 + 2, 2.2, True)

def instance(lib_id, ref, value, x, y, r=0, footprint="", props_at=None, hide_ref=False, extra=None):
    emb, pins = libsym(lib_id)
    if lib_id not in used_libs:
        used_libs.append(lib_id)
    rx, ry, vx, vy = props_at or (x + 2.54, y - 1.27, x + 2.54, y + 1.27)
    hr = " (hide yes)" if hide_ref else ""
    s = [f'(symbol (lib_id "{lib_id}") (at {f(x)} {f(y)} {r}) (unit 1) (exclude_from_sim no) (in_bom {"no" if "TestPoint" in lib_id else "yes"}) (on_board yes) (dnp {"yes" if value == "DNP" else "no"}) (uuid "{uid("s")}")',
         f'(property "Reference" "{ref}" (at {f(rx)} {f(ry)} 0) (effects (font (size 1.27 1.27)) (justify left){hr}))',
         f'(property "Value" "{value}" (at {f(vx)} {f(vy)} 0) (effects (font (size 1.27 1.27)) (justify left)))',
         f'(property "Footprint" "{footprint}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) (hide yes)))']
    for k, v in (extra or {}).items():
        s.append(f'(property "{k}" "{v}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) (hide yes)))')
    for num in pins:
        s.append(f'(pin "{num}" (uuid "{uid("p")}"))')
    s.append(f'(instances (project "cybersnip" (path "/{ROOT}" (reference "{ref}") (unit 1)))))')
    items.append("\n".join(s))
    return pins

def power(net, x, y, d):
    """Power symbol at point x,y; d = direction it should point to."""
    pwr_n[0] += 1
    base = (0, 1) if net == "GND" else (0, -1)
    r = next(a for a in (0, 90, 180, 270) if tuple(round(v) for v in rot(base[0], base[1], a)) == d)
    lx, ly = x + d[0] * 4.5 - (2.5 if d[0] == 0 else (0 if d[0] > 0 else 5)), y + d[1] * 5.2
    instance("power:" + net, f"#PWR{pwr_n[0]:03d}", net, x, y, r, props_at=(x, y, lx, ly), hide_ref=True)

netmap = {}  # (ref, pin) -> net, for verification

def snap(v):
    return round(round(v / 2.54) * 2.54, 2)

def part(lib_id, ref, value, x, y, nets, r=0, stub=2.54, **kw):
    x, y = snap(x), snap(y)
    pins = instance(lib_id, ref, value, x, y, r, **kw)
    for num, (px, py, ang) in pins.items():
        net = nets.get(num, "NC")
        ex, ey = rot(px, -py, r)
        ex, ey = x + ex, y + ey
        a = math.radians(ang)
        dx, dy = rot(-round(math.cos(a)), round(math.sin(a)), r)
        d = (round(dx), round(dy))
        if net == "NC":
            noconn(ex, ey)
            continue
        netmap[(ref, num)] = net
        sx, sy = ex + d[0] * stub, ey + d[1] * stub
        wire(ex, ey, sx, sy)
        if net in POWER:
            power(net, sx, sy, d)
        else:
            label(net, sx, sy, d)
    missing = set(nets) - set(pins)
    assert not missing, (ref, missing)

R, C = "Device:R", "Device:C"
FP_R, FP_C = "Resistor_SMD:R_0603_1608Metric", "Capacitor_SMD:C_0603_1608Metric"
FP_RJ = "cybersnip:RJ45_Wuerth_634008137521"
FP_C12 = "Capacitor_SMD:C_1206_3216Metric"

# =============================================================== POWER SUPPLY
box(15, 20, 260, 92, "Power supply: 2x AA lithium (Energizer L91) in series, 2.4 ... 3.6 V direct, no regulator")
part("Connector_Generic_MountingPin:Conn_01x02_MountingPin", "J4", "JST-PH 2 (battery)", 30, 55, {"1": "VBAT_RAW", "2": "GND", "MP": "GND"}, r=180,
     footprint="Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal", props_at=(41, 62, 41, 64.5))
part("Device:Polyfuse", "F1", "PTC 500mA", 52, 55, {"1": "VBAT_RAW", "2": "VBAT_F"}, footprint="Fuse:Fuse_1206_3216Metric")
part("Transistor_FET:Q_PMOS_GSD", "Q5", "DMG2305UX", 84, 55, {"1": "GND", "3": "VBAT_F", "2": "+BATT"},
     footprint="Package_TO_SOT_SMD:SOT-23", props_at=(89, 53.7, 89, 56.3))
part(C, "C1", "10u", 120, 55, {"1": "+BATT", "2": "GND"}, footprint=FP_C)
part(C, "C5", "100u/6V3 X5R", 136, 55, {"1": "+BATT", "2": "GND"}, footprint=FP_C12)
text("Q5 = reverse polarity protection (P-MOSFET,\ngate to GND). The firmware measures the\nbattery voltage internally via VREFINT -\nno voltage divider needed.\n\nC5 = buffer capacitor: bridges short contact\ninterruptions of the batteries under vibration.\nCeramic (X5R) because of its low leakage.", 160, 44, 1.3)
# Power flags
for i, net in enumerate(("+BATT", "GND")):
    x, y = snap(22 + i * 12), snap(81)
    instance("power:PWR_FLAG", f"#FLG{i+1:03d}", "PWR_FLAG", x, y, 0, props_at=(x, y, x - 4, y - 5.5), hide_ref=True)
    wire(x, y, x, y + 2.54)
    power(net, x, y + 2.54, (0, 1))

# =============================================================== MCU
box(15, 97, 205, 215, "LoRaWAN module Wio-E5 (STM32WLE5JC), ISP/SWD, UART, reset, antenna")
part("cybersnip:Wio-E5", "U1", "Wio-E5 (LoRa-E5-HF)", 95, 150,
     {"1": "+BATT", "2": "GND", "14": "GND", "16": "GND", "22": "GND",
      "17": "NRST", "3": "SWDIO", "4": "SWCLK", "8": "SWO", 
      "23": "K1_SET", "5": "K1_RESET", "20": "K2_SET", "13": "K2_RESET",
      "10": "UART_TX", "9": "UART_RX", "25": "LED_GN", "26": "LED_YE", "24": "BOOT",
      "15": "RF"},
     props_at=(79.76, 128.4, 95, 128.4), footprint="cybersnip:Wio-E5")
part(C, "C7", "100n", 28, 150, {"1": "+BATT", "2": "GND"}, footprint=FP_C)
part(C, "C8", "10u", 40, 150, {"1": "+BATT", "2": "GND"}, footprint=FP_C)
part(C, "C9", "100n", 52, 150, {"1": "NRST", "2": "GND"}, footprint=FP_C)
part("Switch:SW_Push", "SW2", "Reset (long stem, H 13 mm)", 160, 134, {"1": "NRST", "2": "GND"},
     props_at=(155, 127, 155, 129.5), footprint="cybersnip:SW_Wuerth_430182130816")
# Chip antenna with pi network; initial population: 0R only, shunt elements not fitted (DNP)
part(C, "C12", "DNP", 26, 184, {"1": "RF", "2": "GND"}, footprint="Capacitor_SMD:C_0402_1005Metric")
part(R, "R11", "0R", 42, 184, {"1": "RF", "2": "ANT"}, footprint="Resistor_SMD:R_0402_1005Metric")
part(C, "C13", "DNP", 56, 184, {"1": "ANT", "2": "GND"}, footprint="Capacitor_SMD:C_0402_1005Metric")
part("Device:Antenna_Chip", "AE1", "Pulse W3013", 76, 180, {"1": "ANT", "2": "GND"},
     props_at=(60, 170, 60, 172.5), footprint="cybersnip:Antenna_Pulse_W3013")
part("Connector_Generic:Conn_02x07_Odd_Even", "J3", "STDC14 (SWD + UART)", 160, 188,
     {"3": "+BATT", "4": "SWDIO", "5": "GND", "6": "SWCLK", "7": "GND", "8": "SWO",
      "11": "GND", "12": "NRST", "13": "UART_RX", "14": "UART_TX"},
     footprint="Connector_PinHeader_1.27mm:PinHeader_2x07_P1.27mm_Vertical_SMD", props_at=(153, 174, 153, 176.5))
part("Connector:TestPoint", "TP1", "BOOT", 192, 188, {"1": "BOOT"},
     footprint="TestPoint:TestPoint_Pad_D1.5mm", props_at=(194, 184, 194, 186.5))
text("J3 = ST-LINK standard STDC14, 2x7, pitch 1.27 mm, SMD (plain pin header, Samtec FTSH-107 fits as well)\n3 VCC | 4 SWDIO | 5 GND | 6 SWCLK | 7 GND | 8 SWO | 11 GND | 12 NRST | 13 RX (to the Wio-E5) | 14 TX (from the Wio-E5)\nPins 1, 2, 9, 10 stay unconnected. Fits the ribbon cable of the STLINK-V3MINIE (1.65 to 3.6 V).", 60, 204, 1.3)

# =============================================================== LEDs IN THE RJ45 JACKS
box(15, 220, 205, 280, "Series resistors of the LEDs in the RJ45 jacks (green = connected, yellow = disconnected)")
for i, (rr, sig, led) in enumerate((("R5", "LED_GN", "J1_GN"), ("R12", "LED_YE", "J1_YE"), ("R13", "LED_GN", "J2_GN"), ("R14", "LED_YE", "J2_YE"))):
    part(R, rr, "470R", 40 + i * 40, 246, {"1": sig, "2": led}, footprint=FP_R)
text("The LEDs are inside J1 and J2 (forward voltage 1.8 to 2.45 V according to the datasheet). Flash them only briefly.", 20, 272, 1.3)

# =============================================================== RELAYS + ETHERNET
box(215, 97, 405, 250, "CAT7 disconnector: 2x latching relay DPDT (pairs 1/2 and 3/6), drivers")
part("cybersnip:RJ45_LED_634008137521", "J1", "RJ45 top (A) 634008137521", 246, 150,
     {"1": "ETH_A1", "2": "ETH_A2", "3": "ETH_A3", "6": "ETH_A6", "4": "ETH_P4", "5": "ETH_P5", "7": "ETH_P7",
      "8": "ETH_P8", "SH": "SHIELD", "9": "J1_YE", "10": "GND", "11": "J1_GN", "12": "GND"}, footprint=FP_RJ, props_at=(236, 133, 236, 135.5))
part("cybersnip:RJ45_LED_634008137521", "J2", "RJ45 bottom (B) 634008137521", 374, 150,
     {"1": "ETH_B1", "2": "ETH_B2", "3": "ETH_B3", "6": "ETH_B6", "4": "ETH_P4", "5": "ETH_P5", "7": "ETH_P7",
      "8": "ETH_P8", "SH": "SHIELD", "9": "J2_YE", "10": "GND", "11": "J2_GN", "12": "GND"}, r=180, footprint=FP_RJ, props_at=(366, 164.5, 366, 167))
def relay(ref, x, y, k, a1, a2):
    part("cybersnip:TQ2SA-L2-3V", ref, "TQ2SA-L2-3V", x, y,
         {"1": "+BATT", "5": f"{k}_SET_D", "10": "+BATT", "6": f"{k}_RST_D",
          "3": f"ETH_A{a1}", "4": f"ETH_B{a1}", "2": "NC",
          "8": f"ETH_A{a2}", "7": f"ETH_B{a2}", "9": "NC"},
         props_at=(x + 22, y - 1.27, x + 22, y + 1.27), footprint="cybersnip:Relay_Panasonic_TQ2SA")
relay("K1", 310, 130, "K1", 2, 1)  # contacts swapped: fewer crossings in the layout
relay("K2", 310, 182, "K2", 3, 6)
for i, (sig, drain) in enumerate((("K1_SET", "K1_SET_D"), ("K1_RESET", "K1_RST_D"),
                                   ("K2_SET", "K2_SET_D"), ("K2_RESET", "K2_RST_D"))):
    qx = 247 + i * 42
    part("Transistor_FET:AO3400A", f"Q{i+1}", "AO3400A", qx, 232, {"1": sig, "3": drain, "2": "GND"},
         footprint="Package_TO_SOT_SMD:SOT-23", props_at=(qx + 4.5, 230.7, qx + 4.5, 233.3))
    part(R, f"R{i+6}", "100k", qx - 22, 232, {"1": sig, "2": "GND"}, footprint=FP_R,
         props_at=(qx - 20.5, 230.7, qx - 20.5, 233.3))
    part("Device:D", f"D{i+3}", "1N4148W", qx + 15, 232, {"1": "+BATT", "2": drain}, r=270,
         footprint="Diode_SMD:D_SOD-123", props_at=(qx + 17, 230.7, qx + 17, 233.3))
part(R, "R10", "1M", 370, 195, {"1": "SHIELD", "2": "GND"}, footprint="Resistor_SMD:R_1206_3216Metric")
part(C, "C11", "1n/2kV", 384, 195, {"1": "SHIELD", "2": "GND"}, footprint="Capacitor_SMD:C_1206_3216Metric")

# =============================================================== NOTES
box(265, 20, 405, 92, "Notes")
text(
    "1) SET pulse (approx. 10 ms) = connected: contacts 3-4 / 8-7 closed.\n"
    "   RESET pulse = disconnected. Latching: no holding current, the state\n"
    "   is kept even without batteries.\n"
    "2) K1 disconnects pair 1/2, K2 disconnects pair 3/6. Without these pairs\n"
    "   neither 10/100/1000BASE-T nor 2.5G/10G can link (autonegotiation).\n"
    "   Pairs 4/5 and 7/8 and the shield are connected through (PoE mode B\n"
    "   stays intact). Full 8-wire disconnection needs 2 more relays.\n"
    "3) Supply directly from 2 cells: the Wio-E5 works from 1.8 to 3.6 V.\n"
    "   Fresh L91 cells are at approx. 3.6 V open circuit (upper limit, check).\n"
    "   Relays 3 V: operate voltage approx. 2.25 V -> the firmware reports\n"
    "   low battery in good time before that.\n"
    "4) C5 (100 uF) buffers contact interruptions of the batteries: seconds\n"
    "   in sleep, approx. 15 ms with the controller active, < 1 ms during LoRa TX.\n"
    "5) Leave U1 pin 28 (PB0) open. BOOT (PB13) only for the factory bootloader.\n"
    "6) All SMD: J4 = JST PH for a 2xAA holder with cable, J1/J2 = Wuerth 634008137521,\n"
    "   K1/K2 = Panasonic TQ2SA-L2-3V (coil + on pins 1 and 10),\n"
    "   SW2 = Wuerth 430182130816 (pads 1+3 = NRST, 2+4 = GND).\n"
    "   SW2 only restarts the controller, the relays keep their state.\n"
    "   AE1 = Pulse W3013: at the edge, min. 10 mm from the corner, keep-out\n"
    "   10.8 x 8.25 mm on all layers, RF trace 50 ohms. Fit C12/R11/C13\n"
    "   after measuring in the finished enclosure.\n"
    "7) Route the Ethernet pairs as 100 ohm differential pairs, short and\n"
    "   symmetrical, across the relays.", 268, 28, 1.3)

# ---------------------------------------------------------------- output
libs = "\n".join(libsym(l)[0] for l in used_libs)
doc = f'''(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0") (uuid "{ROOT}") (paper "A3")
(title_block (title "cybersnip - LoRaWAN network disconnector") (date "2026-12-17") (rev "1.0") (company "cybersnip") (comment 1 "Out-of-band network kill switch over LoRa"))
(lib_symbols
{libs}
)
{chr(10).join(items)}
(sheet_instances (path "/" (page "1")))
(embedded_fonts no)
)
'''
open(OUT, "w").write(doc)
import json
json.dump({f"{r}.{p}": n for (r, p), n in netmap.items()}, open(os.path.join(os.path.dirname(OUT), "expected_nets.json"), "w"), indent=1, sort_keys=True)
print("written:", OUT, len(netmap), "pins")

# Project library + project files, so that KiCad knows the Wio-E5 symbol
D = os.path.dirname(OUT)
open(os.path.join(D, "cybersnip.kicad_sym"), "w").write(
    '(kicad_symbol_lib (version 20241209) (generator "cybersnip") (generator_version "9.0")\n' + WIO_E5 + "\n" + TQ2 + "\n" + RJ + "\n)\n")
open(os.path.join(D, "sym-lib-table"), "w").write(
    '(sym_lib_table\n  (version 7)\n  (lib (name "cybersnip")(type "KiCad")(uri "${KIPRJMOD}/cybersnip.kicad_sym")(options "")(descr "cybersnip project symbols"))\n)\n')
pro = os.path.join(D, "cybersnip.kicad_pro")
if not os.path.exists(pro):
    open(pro, "w").write('{\n  "meta": {"filename": "cybersnip.kicad_pro", "version": 3},\n  "sheets": [],\n  "text_variables": {}\n}\n')
