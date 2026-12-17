#!/usr/bin/env python3
"""Zeichnet die Projekt-Footprints (cybersnip.pretty) nach den Datenblaettern und einfache 3D-Koerper (3d/*.wrl).
Ansicht immer von oben, y nach unten, Masse in mm."""
import os
D = os.path.dirname(os.path.abspath(__file__))
def line(x1, y1, x2, y2, l, w): return f'(fp_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) (stroke (width {w}) (type solid)) (layer "{l}"))'
def rect(x1, y1, x2, y2, l, w): return [line(x1, y1, x2, y1, l, w), line(x2, y1, x2, y2, l, w), line(x2, y2, x1, y2, l, w), line(x1, y2, x1, y1, l, w)]
def pad(n, x, y, w, h): return f'(pad "{n}" smd rect (at {x:.3f} {y:.3f}) (size {w} {h}) (layers "F.Cu" "F.Mask" "F.Paste"))'
def dot(x, y): return f'(fp_circle (center {x:.3f} {y:.3f}) (end {x+.15:.3f} {y:.3f}) (stroke (width 0.3) (type solid)) (fill yes) (layer "F.SilkS"))'
def write(name, descr, body, ref_y, val_y, boxes):
    txt = [f'(footprint "{name}" (version 20241229) (generator "cybersnip") (layer "F.Cu") (descr "{descr}") (attr smd)',
           f'(property "Reference" "REF**" (at 0 {ref_y} 0) (layer "F.SilkS") (effects (font (size 0.8 0.8) (thickness 0.13))))',
           f'(property "Value" "{name}" (at 0 {val_y} 0) (layer "F.Fab") (effects (font (size 0.8 0.8) (thickness 0.12))))'] + body
    txt.append(f'(model "${{KIPRJMOD}}/3d/{name}.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0))))')
    open(f"{D}/cybersnip.pretty/{name}.kicad_mod", "w").write("\n".join(txt) + "\n"); wrl(name, boxes)
def wrl(name, boxes):  # (x1,y1,z1,x2,y2,z2,(r,g,b)); 1 Einheit = 2,54 mm
    o = ["#VRML V2.0 utf8"]; k = 2.54
    for x1, y1, z1, x2, y2, z2, c in boxes:
        o.append(f"Transform {{ translation {(x1+x2)/2/k:.4f} {-(y1+y2)/2/k:.4f} {(z1+z2)/2/k:.4f} children Shape {{ appearance Appearance {{ material Material {{ diffuseColor {c[0]} {c[1]} {c[2]} ambientIntensity 0.4 }} }} geometry Box {{ size {(x2-x1)/k:.4f} {(y2-y1)/k:.4f} {(z2-z1)/k:.4f} }} }} }}")
    open(f"{D}/3d/{name}.wrl", "w").write("\n".join(o) + "\n")
MET, BLK, WHT = (.75, .76, .78), (.08, .08, .09), (.9, .9, .88)

# ---- Wuerth 634008137521 (Datenblatt Rev. 003.001): Ursprung Mitte zwischen den Fuehrungsloechern, Oeffnung zeigt nach unten (+y)
# Abweichungen: Kontakt-Pads 0,7 statt 0,8 mm breit (Abstand 0,32 mm), Schirm-Pads beginnen 0,28 mm neben dem Loch (im Datenblatt angeschnitten)
b = [pad(n, 3.57 - 1.02 * (n - 1), -9.76, .7, 4.5) for n in range(1, 9)]
b += [pad(n, x, -10.8, .8, 3.05) for n, x in ((9, -6.98), (10, -5.71), (11, 5.71), (12, 6.98))]      # 9+/10- gelb, 11+/12- gruen
b += [pad("SH", s * 9.0775, 0, 1.655, 3.89) for s in (-1, 1)]
b += [f'(pad "" np_thru_hole circle (at {s*6.35} 0) (size 3.25 3.25) (drill 3.25) (layers "*.Cu" "*.Mask"))' for s in (-1, 1)]
b += rect(-8.2, -10.3, 8.2, 5.4, "F.Fab", .1)
b += [line(s * 8.35, -10.45, s * 8.35, -2.3, "F.SilkS", .12) for s in (-1, 1)] + [line(s * 8.35, -10.45, s * 7.7, -10.45, "F.SilkS", .12) for s in (-1, 1)]
c = [(-8.45, 5.6), (-8.45, 2.2), (-10.15, 2.2), (-10.15, -2.2), (-8.45, -2.2), (-8.45, -12.6)]; c += [(-x, y) for x, y in reversed(c)]
b += [line(*p, *q, "F.CrtYd", .05) for p, q in zip(c, c[1:] + c[:1])]
b += [line(-8.2, 3.1, 8.2, 3.1, "Dwgs.User", .1)]
write("RJ45_Wuerth_634008137521", "Wuerth WR-MJ 634008137521, RJ45 SMD geschirmt, LED gelb (9+/10-) und gruen (11+/12-), EMI-Federn", b, -6, -3,
      [(-8.2, -10.3, .1, 8.2, 5.3, 13.4, MET), (-5.9, 5.3, 1.8, 5.9, 5.43, 9.6, BLK), (-7.25, 5.3, 10.3, -4.1, 5.45, 12.5, (.95, .8, .1)), (4.1, 5.3, 10.3, 7.25, 5.45, 12.5, (.15, .85, .3))]
      + [(min(s * 8.2, s * 11.3), 1.2, z, max(s * 8.2, s * 11.3), 1.6, z + 1.9, MET) for s in (-1, 1) for z in (2.6, 7.5)]
      + [(s * 5 - 1, 1.2, 13.4, s * 5 + 1, 1.6, 16.4, MET) for s in (-1, 1)])

# ---- TQ2SA (ASCTB14E S. 11), Pads von oben
b = [pad(i + 1, -5.08 + 2.54 * i, 4.78, 1, 2.94) for i in range(5)] + [pad(10 - i, -5.08 + 2.54 * i, -4.78, 1, 2.94) for i in range(5)]
b += [pad("", s * 7, 0, 1, 2.94) for s in (-1, 1)]
b += rect(-7, -4.5, 7, 4.5, "F.Fab", .1) + [line(-7.15, y1, -7.15, y2, "F.SilkS", .12) for y1, y2 in ((-4.6, -1.8), (1.8, 4.6))]
b += [line(7.15, y1, 7.15, y2, "F.SilkS", .12) for y1, y2 in ((-4.6, -1.8), (1.8, 4.6))] + [dot(-6.2, 6.6)] + rect(-7.75, -6.5, 7.75, 6.5, "F.CrtYd", .05)
write("Relay_Panasonic_TQ2SA", "Panasonic TQ2SA (SMD, Typ SA), 2 Wechsler, ASCTB14E S. 11", b, 0, 1.6, [(-7, -4.5, .2, 7, 4.5, 5.6, WHT), (-6.8, -4.3, 5.6, -5.8, 4.3, 5.63, BLK)])

# ---- Wio-E5 (Datenblatt V1.1 S. 13)
b = []
for i in range(7):
    o = -3.75 + 1.25 * i
    b += [pad(1 + i, -6, o, 2.3, 1), pad(8 + i, o, 6, 1, 2.3), pad(15 + i, 6, -o, 2.3, 1), pad(22 + i, -o, -6, 1, 2.3)]
b += rect(-6, -6, 6, 6, "F.Fab", .1) + [dot(-6.6, -5.2)] + rect(-7.4, -7.4, 7.4, 7.4, "F.CrtYd", .05)
write("Wio-E5", "Seeed Wio-E5 / LoRa-E5, 12x12 mm, 28 Pads, Datenblatt V1.1 S. 13", b, 0, 1.6, [(-6, -6, 0, 6, 6, .8, (.05, .3, .15)), (-5.3, -5.3, .8, 5.3, 5.3, 2.5, MET)])

# ---- Wuerth 430182130816
b = [pad(n, x, y, 1.55, 1.3) for n, x, y in ((1, -3.975, -2.25), (1, 3.975, -2.25), (2, -3.975, 2.25), (2, 3.975, 2.25))]
b += rect(-3.1, -3.1, 3.1, 3.1, "F.Fab", .1) + [line(-3.1, s * 3.25, 3.1, s * 3.25, "F.SilkS", .12) for s in (-1, 1)] + [line(s * 3.25, -1.3, s * 3.25, 1.3, "F.SilkS", .12) for s in (-1, 1)]
b += rect(-5, -3.5, 5, 3.5, "F.CrtYd", .05)
write("SW_Wuerth_430182130816", "Wuerth WS-TASV 6x6 mm SMD, Hoehe 13 mm; Pads 1+3 = 1, 2+4 = 2", b, -4.2, 0, [(-3.1, -3.1, 0, 3.1, 3.1, 3.3, BLK), (-1.5, -1.5, 3.3, 1.5, 1.5, 13, BLK)])

# ---- Pulse W3013: Ursprung Platinenkante Mitte, Kante liegt bei y=0, Platine nach -y; Speisung rechts
b = [pad(1, 4.8, -2.875, 2.2, 1.45), pad(2, 4.8, -1.125, 2.2, 1.45), pad(2, -4.8, -2, 2.2, 3.2)]
b = [x[:-1] + " (zone_connect 2))" if x.startswith('(pad "2"') else x for x in b]
b += rect(-5, -3.6, 5, -.4, "F.Fab", .1) + rect(-5.5, -8.4, 5.5, 0, "F.CrtYd", .05)
pts = [(-5.4, -8.25), (5.4, -8.25), (5.4, -3.6), (3.7, -3.6), (3.7, -.4), (3.7, 0), (-3.7, 0), (-3.7, -3.6), (-5.4, -3.6)]
def zone(layers, P): return (f'(zone (net 0) (net_name "") (layers {layers}) (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25) '
    '(keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed)) (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts '
    + " ".join(f"(xy {x} {y})" for x, y in P) + ")))")
b += [zone('"F.Cu"', pts), zone('"In1.Cu" "In2.Cu" "B.Cu"', [(-5.4, -8.25), (5.4, -8.25), (5.4, 0), (-5.4, 0)])]
write("Antenna_Pulse_W3013", "Pulse W3013 868 MHz, Datenblatt S. 4-7, Freiflaeche 10,8 x 8,25 mm auf allen Lagen", b, -5, -6.5, [(-5, -3.6, 0, 5, -.4, 4, (.85, .83, .78))])

# ---- Batteriepack (Adafruit 4194, 58,2 x 32 x 13,6): nur 3D-Darstellung, liegt 7 mm ueber der Platine
wrl("Batteriepack", [(-29.1, -16, 7, 29.1, 16, 8.5, BLK), (-29.1, -16, 7, -27.6, 16, 18, BLK), (27.6, -16, 7, 29.1, 16, 18, BLK)]
    + [(-25.2, s * 7.6 - 7, 8.5, 25.2, s * 7.6 + 7, 20.6, (.55, .58, .62)) for s in (-1, 1)])
open(f"{D}/fp-lib-table", "w").write('(fp_lib_table\n  (version 7)\n  (lib (name "cybersnip")(type "KiCad")(uri "${KIPRJMOD}/cybersnip.pretty")(options "")(descr "cybersnip Footprints"))\n)\n')
print("Footprints geschrieben")
