#!/usr/bin/env python3
"""Footprints of the universal board: copies the unchanged ones from ../cybersnip.pretty and draws the new ones
from the datasheets (Wuerth 749022011, Silvertel Ag9900-LPB). Top view, y downwards, mm."""
import os, shutil
D = os.path.dirname(os.path.abspath(__file__)); UP = os.path.dirname(D)
for d in ("cybersnip.pretty", "3d"): os.makedirs(f"{D}/{d}", exist_ok=True)
src = open(f"{UP}/gen_footprints.py").read()
ns = {"__file__": f"{D}/x"}; exec(src[:src.index("# ---- Wuerth 634008137521")], ns)      # helper functions only
pad, rect, line, dot, write = (ns[k] for k in ("pad", "rect", "line", "dot", "write")); MET, BLK = ns["MET"], ns["BLK"]
for n in ("RJ45_Wuerth_634008137521", "Relay_Panasonic_TQ2SA", "SW_Wuerth_430182130816", "Antenna_Pulse_W3013", "Wio-E5"):
    shutil.copy(f"{UP}/cybersnip.pretty/{n}.kicad_mod", f"{D}/cybersnip.pretty/"); shutil.copy(f"{UP}/3d/{n}.wrl", f"{D}/3d/")

# ---- Wuerth 749022011 (rev. 002.000): 1-12 at the bottom from the left, 13-24 at the top from the right
yc, l = (17.15 + 11.91) / 4, (17.15 - 11.91) / 2
b = [pad(i + 1, -6.985 + 1.27 * i, yc, .76, l) for i in range(12)] + [pad(24 - i, -6.985 + 1.27 * i, -yc, .76, l) for i in range(12)]
b += rect(-8.8, -6.1, 8.8, 6.1, "F.Fab", .1) + [line(s * 8.92, -6.2, s * 8.92, 6.2, "F.SilkS", .12) for s in (-1, 1)] + [dot(-8.1, 7.3)] + rect(-9.1, -8.85, 9.1, 8.85, "F.CrtYd", .05)
write("LAN_Wuerth_749022011", "Wuerth WE-LAN 749022011, 24 pins, pitch 1.27 mm, height 6.0 mm, datasheet rev. 002.000", b, 0, 1.6, [(-8.8, -6.1, .1, 8.8, 6.1, 6.0, BLK)])

# ---- Silvertel Ag9900-LPB (V3.5, figures 2, 18 and 21, reflow): the datasheet reference is pad 1, here the centre of the module
X, Y = 16.59 / 2, 11.58 / 2
t = lambda x, y: (x - X, Y - y)
b = [pad(n, *t(x, y), w, h) for n, x, y, w, h in ((1, 0, 0, 3.81, 1.83), (2, 15.19, .94, 1.83, 3.81), (3, 17.53, .94, 1.83, 3.81), (4, 16.59, 11.58, 3.81, 1.83), (5, 0, 11.58, 3.81, 1.83))]
iso = [(-3, 1.12), (2.44, 1.12), (2.44, -2.19), (14.1, -2.19), (14.1, 4.87), (19.6, 4.87), (19.6, 7.87), (11.1, 7.87), (11.1, .81), (5.44, .81), (5.44, 4.12), (-3, 4.12)]
b += [line(*t(*p), *t(*q), "Dwgs.User", .1) for p, q in zip(iso, iso[1:] + iso[:1])]
b.append('(zone (net 0) (net_name "") (layers "F.Cu" "In1.Cu" "In2.Cu" "B.Cu") (name "PoE isolation 3 mm") (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25) '
         '(keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed)) (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts '
         + " ".join("(xy %.3f %.3f)" % t(*p) for p in iso) + ")))")
b += rect(-10.6, -6.96, 10.6, 6.96, "F.Fab", .1) + rect(-11.41, -7.76, 11.41, 7.76, "F.CrtYd", .05) + [dot(-9.6, 7.35)]
b += [line(-10.75, -7.1, 10.75, -7.1, "F.SilkS", .12)] + [line(s * 10.75, -7.1, s * 10.75, 7.1, "F.SilkS", .12) for s in (-1, 1)]
write("PoE_Silvertel_Ag9900-LPB", "Silvertel Ag9900-LPB, PoE module SMD, 21.2 x 13.9 mm, height 8.0 (max. 9.2) mm, datasheet V3.5", b, 0, 1.6, [(-10.6, -6.96, 1.7, 10.6, 6.96, 2.9, (.05, .3, .15)), (-5, -5, 2.9, 4, 5, 8, BLK)])
open(f"{D}/fp-lib-table", "w").write('(fp_lib_table\n  (version 7)\n  (lib (name "cybersnip")(type "KiCad")(uri "${KIPRJMOD}/cybersnip.pretty")(options "")(descr "cybersnip footprints"))\n)\n')
print("footprints written")
