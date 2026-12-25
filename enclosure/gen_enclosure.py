#!/usr/bin/env python3
"""Generates the two-part cybersnip enclosure for 3D printing (board Rev. 1.0, 65 x 65 mm).
The lid snaps into the lower part on all four walls and is held by two screws M2.5 x 10 from below
at the two diagonal corners away from the antenna; pins keep the board in place at the other two.

Output in this folder:
  lower-part.stl            black, floor on the print bed
  lid-black.stl             lid, top face on the print bed
  lid-logo-grey.stl         logo inlay, grey  (same position as the lid)
  lid-logo-green.stl        logo inlay, green (same position as the lid)
  cybersnip-enclosure.3mf   all four bodies with colours
  preview.png, preview-inside.png

Requires: pip install manifold3d shapely fonttools numpy pillow
The font of the wordmark is read from logo/src/fonts/neuropol.otf.
Coordinates: x as in KiCad, y mirrored (y = 65 - KiCad y), z upwards, dimensions in mm."""
import math, os, struct, zipfile
import numpy as np
import manifold3d as m3
from shapely.geometry import Polygon, LineString, Point, box
from shapely.ops import unary_union
from shapely.geometry.polygon import orient
from shapely import affinity
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen

D = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(D, "..", "logo", "src", "fonts", "neuropol.otf")

# ---- Board and components (from hardware/gen_pcb.py and gen_footprints.py)
W = 65.0                      # board 65 x 65, corner radius 4
PCB_T = 1.6
HOLES = [(4, 4), (61, 4), (4, 61), (61, 61)]      # holes 2.7 mm
JACK_X, JACK_W, JACK_H = 32.5, 16.4, 13.4         # RJ45 on both y edges, protrudes 2.2 mm
RESET = (12.05, 65 - 5.6)                         # button SW2, stem ends 13 mm above the board
RESET_H = 13.0
PACK = (3.4, 16.5, 61.6, 48.5)                    # battery holder 58.2 x 32, rests on the relays
PACK_TOP = 20.6                                   # top above the board

# ---- Enclosure
GAP = 0.6          # clearance around the board
WALL = 2.8
RIM = 1.5          # outer part of the wall that forms the rim of the lower part; the lid tongue is the rest minus 0.2 mm
FLOOR = 2.0
TOP = 2.0
STANDOFF = 2.5     # board above the floor
HEADROOM = 0.6     # clearance above the battery holder
LIP = 5.0          # height of the step between lower part and lid
SNAP = 0.8         # height of the snap ridge; smaller = easier to open
SNAP_SIDE = [(12.5, 52.5)]            # snap ridges on the two walls without a jack, from y to y
SNAP_JACK = [(9.0, 21.0), (44.0, 56.0)]  # snap ridges on the two walls with a jack, left and right of the opening
SNAP_HOLD = 30     # angle of the holding face against the split plane in degrees; smaller = holds harder
SNAP_Z = 2.2       # tip of the snap ridge above the split plane
SCREWS = [(61, 4), (4, 61)]   # corners with a screw M2.5 x 10 from below: the diagonal away from the antenna, which is at (52.5, 65)
PINS = [h for h in HOLES if h not in SCREWS]
PIN_D = 2.3        # pins of the posts in the board holes without a screw
CHAMFER = 0.8
INLAY = 0.6        # depth of the logo inlay (3 layers of 0.2 mm)
LOGO_ROT = 90      # 90: the cable in the logo is in line with the two jacks; 0: across
LOGO_W = 55.0      # width of the wordmark

ZP0 = FLOOR + STANDOFF          # bottom of the board
ZP = ZP0 + PCB_T                # top of the board = split plane
ZC = ZP + PACK_TOP + HEADROOM   # ceiling inside
ZT = ZC + TOP                   # top of the lid
A0, A1 = -GAP - WALL, W + GAP + WALL          # outer dimension
SEG = 96


def rrect(x0, y0, x1, y1, r):
    return box(x0 + r, y0 + r, x1 - r, y1 - r).buffer(r, quad_segs=SEG // 4)


def cs(shape):
    """shapely -> manifold CrossSection"""
    polys = [shape] if shape.geom_type == "Polygon" else list(shape.geoms)
    rings = []
    for p in polys:
        if p.is_empty: continue
        p = orient(p, 1)                                   # outline counter-clockwise, holes clockwise
        rings.append(np.array(p.exterior.coords)[:-1])
        rings += [np.array(i.coords)[:-1] for i in p.interiors]
    return m3.CrossSection(rings)


def prism(shape, z0, z1):
    return m3.Manifold.extrude(cs(shape), z1 - z0).translate((0, 0, z0))


def taper(shape, z0, z1, small_at_top):
    """Chamfer: the cross-section shrinks by CHAMFER towards one side"""
    cx = cy = (A0 + A1) / 2
    k = (A1 - A0 - 2 * CHAMFER) / (A1 - A0)
    c = cs(affinity.translate(shape, -cx, -cy))
    if small_at_top:
        b = m3.Manifold.extrude(c, z1 - z0, scale_top=(k, k))
    else:
        b = m3.Manifold.extrude(c.scale((k, k)), z1 - z0, scale_top=(1 / k, 1 / k))
    return b.translate((cx, cy, z0))


def cyl(x, y, d, z0, z1):
    return m3.Manifold.cylinder(z1 - z0, d / 2, quality=48).translate((x, y, z0))


def cube(x0, y0, z0, x1, y1, z1):
    return m3.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def ridge(pts):
    """Triangle in (x, z) as bars along the wall: on the walls without a jack over SNAP_SIDE, on the walls with a jack over SNAP_JACK"""
    c = cs(Polygon(pts))
    def bars(spans):
        a = union([m3.Manifold.extrude(c, y1 - y0).rotate((90, 0, 0)).translate((0, y1, 0)) for y0, y1 in spans])
        return a + a.mirror((1, 0, 0)).translate((W, 0, 0))
    return bars(SNAP_SIDE) + bars(SNAP_JACK).translate((-W / 2, -W / 2, 0)).rotate((0, 0, 90)).translate((W / 2, W / 2, 0))


def union(parts):
    return m3.Manifold.batch_boolean(parts, m3.OpType.Add)


# ---------------------------------------------------------------- Logo (2D, mm, centre at the origin)
def arc(cx, cy, r, x0, x1, n=40):
    a0, a1 = math.acos((x0 - cx) / r), math.acos((x1 - cx) / r)
    return [(cx + r * math.cos(a), cy - r * math.sin(a)) for a in np.linspace(a0, a1, n)]


def symbol():
    """Symbol from logo/export/symbol-dark.svg (viewBox units, y downwards). Returns (grey, green)."""
    st = lambda pts, w: LineString(pts).buffer(w / 2, cap_style="round", quad_segs=12)
    waves = unary_union([st(arc(60, 39 + math.sqrt(22**2 - 19**2), 22, 41, 79), 4),
                         st(arc(60, 34 + math.sqrt(32**2 - 28**2), 32, 32, 88), 4),
                         st(arc(60, 29 + math.sqrt(42**2 - 36**2), 42, 24, 96), 4)])
    half = [Polygon([(93, 94), (67, 94), (70, 102), (93, 102)])]
    half += [st([(a, y), (b, y)], 1.5) for a, b, y in ((67.4, 65.2, 95.6), (68.3, 66.1, 98), (69.2, 67.0, 100.4))]
    plug = unary_union([Polygon([(92, 94), (98, 92), (98, 104), (92, 102)]), rrect(98, 91, 116, 105, 1.5), st([(114, 91), (101, 86.5)], 2.5)])
    plug = plug.difference(unary_union([rrect(x, 92.5, x + 1.6, 97, .4) for x in (105.5, 109, 112.5)]))
    right = unary_union(half + [plug])
    cable = unary_union([right, affinity.scale(right, -1, 1, origin=(60, 0))])
    cable = cable.difference(unary_union([st([(56, 74), (37, 104)], 8.5), st([(64, 74), (83, 104)], 8.5)]))
    ring = lambda x: Point(x, 48).buffer(11, quad_segs=24).difference(Point(x, 48).buffer(5, quad_segs=24))
    scissors = unary_union([ring(48), ring(72), st([(68.4, 55.2), (37, 104)], 6), st([(51.6, 55.2), (83, 104)], 6)])
    scissors = scissors.difference(Point(60, 68.3).buffer(3, quad_segs=16))
    return unary_union([cable, scissors]), waves


def wordmark(text):
    """Outlines from the font, y upwards, font units"""
    f = TTFont(FONT); gs = f.getGlyphSet(); cmap = f.getBestCmap()
    out, x = [], 0
    for ch in text:
        g = gs[cmap[ord(ch)]]; pen = RecordingPen(); g.draw(pen)
        rings, cur = [], []
        for op, a in pen.value:
            if op == "moveTo": cur = [a[0]]
            elif op == "lineTo": cur.append(a[0])
            elif op == "curveTo":
                p0 = cur[-1]; p1, p2, p3 = a
                for t in np.linspace(0, 1, 13)[1:]:
                    cur.append(tuple((1 - t)**3 * np.array(p0) + 3 * (1 - t)**2 * t * np.array(p1) + 3 * (1 - t) * t**2 * np.array(p2) + t**3 * np.array(p3)))
            elif op == "qCurveTo":
                raise SystemExit("unexpected curve type in the font")
            elif op in ("closePath", "endPath"):
                if len(cur) > 2: rings.append(cur)
        shape = Polygon()
        for r in rings: shape = shape.symmetric_difference(Polygon(r).buffer(0))
        out.append(affinity.translate(shape, x, 0)); x += g.width
    return out, x


def logo():
    grey, green = symbol()
    s = 0.40                                             # mm per unit of the symbol
    flip = lambda g: affinity.scale(g, s, -s, origin=(60, 65))
    grey, green = flip(grey), flip(green)
    b = grey.union(green).bounds
    glyphs, adv = wordmark("cybersnip")
    k = LOGO_W / unary_union(glyphs).bounds[2]
    word = [affinity.scale(g, k, k, origin=(0, 0)) for g in glyphs]
    wb = unary_union(word).bounds
    gap = 4.0
    total = (b[3] - b[1]) + gap + (wb[3] - wb[1])
    sym_dy = total / 2 - b[3]                             # symbol on top
    word_dy = -total / 2 - wb[1]
    word_dx = -(wb[0] + wb[2]) / 2
    grey = affinity.translate(grey, -(b[0] + b[2]) / 2, sym_dy)
    green = affinity.translate(green, -(b[0] + b[2]) / 2, sym_dy)
    word = [affinity.translate(g, word_dx, word_dy) for g in word]
    grey = unary_union([grey] + word[:5])                 # "cyber"
    green = unary_union([green] + word[5:])               # "snip"
    green = green.difference(grey.buffer(0.45))           # black gap where the two colours would touch
    clean = lambda g: g.buffer(-0.12).buffer(0.12).simplify(0.01)     # removes slivers no nozzle can print
    place = lambda g: affinity.translate(affinity.rotate(clean(g), LOGO_ROT, origin=(0, 0)), W / 2, W / 2)
    return place(grey), place(green)


# ---------------------------------------------------------------- Bodies
def build():
    outer = rrect(A0, A0, A1, A1, 4 + GAP + WALL)
    inner = rrect(-GAP, -GAP, W + GAP, W + GAP, 4 + GAP)
    lip_in = outer.buffer(-RIM)                           # lower part: outer part of the wall
    tongue = outer.buffer(-(RIM + 0.2))                   # lid: inner part, 0.2 mm clearance
    # openings for the jacks, through both walls
    jack = cube(JACK_X - JACK_W / 2 - 0.5, A0 - 1, ZP, JACK_X + JACK_W / 2 + 0.5, A1 + 1, ZP + JACK_H + 0.5)
    jack -= cube(JACK_X - 20, 4, 0, JACK_X + 20, W - 4, 99)

    # Lower part
    lower = union([taper(outer, 0, CHAMFER, False), prism(outer, CHAMFER, ZP),
                   prism(outer.difference(lip_in), ZP, ZP + LIP)])
    lower -= prism(inner, FLOOR, ZP + LIP + 1)
    lower += union([cyl(x, y, 6.4, FLOOR, ZP0) for x, y in HOLES])
    lower += union([cyl(x, y, PIN_D, ZP0 - 0.1, ZP + 2.0) for x, y in PINS])      # pins keep the board in place
    # screw corners: through hole 2.9 mm and counterbore for the head from below
    lower -= union([cyl(x, y, 2.9, -1, ZP0 + 1) for x, y in SCREWS] + [cyl(x, y, 5.6, -1, 1.4) for x, y in SCREWS])
    # snap groove inside the step, 0.1 mm larger than the ridge on the lid
    xt, zs = A0 + RIM + 0.2, ZP + SNAP_Z                    # outer face of the lid tongue
    hold = math.tan(math.radians(SNAP_HOLD))
    lower -= ridge([(xt + 0.1, zs - 2 * (SNAP + 0.2)), (xt - SNAP - 0.1, zs), (xt - SNAP - 0.1, zs + 0.25), (xt + 0.1, zs + 0.25 + hold * (SNAP + 0.2))])
    lower -= jack

    # Lid
    lid = union([prism(outer, ZP + LIP + 0.15, ZT - CHAMFER), taper(outer, ZT - CHAMFER, ZT, True),
                 prism(tongue, ZP + 0.1, ZP + LIP + 0.15)])
    lid -= prism(inner, 0, ZC)
    px0, py0, px1, py1 = PACK
    c = 0.5                                                # clearance between ribs and battery holder
    ribs = [cube(22, py0 - c - 1, ZC - 6, 43, py0 - c, ZC), cube(22, py1 + c, ZC - 6, 43, py1 + c + 1, ZC),
            cube(px0 - c - 1, 24, ZC - 6, px0 - c, 41, ZC), cube(px1 + c, 24, ZC - 6, px1 + c + 1, 41, ZC)]
    lid += union([cyl(x, y, 6.4, ZP, ZC) for x, y in HOLES] + ribs + [cyl(*RESET, 6.4, ZP + RESET_H + 0.7, ZC)])
    lid -= union([cyl(x, y, PIN_D + 0.6, ZP - 1, ZP + 2.6) for x, y in PINS] + [cyl(*RESET, 3.6, ZP, ZT + 1)])
    lid -= union([cyl(x, y, 2.1, ZP - 1, ZP + 9) for x, y in SCREWS])                # pilot holes, the screws cut their own thread
    # snap ridge on the outside of the tongue: shallow lead-in below, flat tip, holding face at SNAP_HOLD above
    lid += ridge([(xt + 0.3, zs - 2 * SNAP), (xt, zs - 2 * SNAP), (xt - SNAP, zs), (xt - SNAP, zs + 0.2), (xt, zs + 0.2 + hold * SNAP), (xt + 0.3, zs + 0.2 + hold * SNAP)])
    # notch in the joint on the two walls without a jack: lever the lid off there with a coin or a screwdriver
    ym = W / 2
    lid -= union([cube(x0, ym - 5, ZP + LIP, x0 + 2, ym + 5, ZP + LIP + 1.6) for x0 in (A0 - 1, A1 - 1)])
    lid -= jack

    grey2, green2 = logo()
    grey = prism(grey2, ZT - INLAY, ZT) ^ lid              # only where there is lid material
    green = prism(green2, ZT - INLAY, ZT) ^ lid
    lid = lid - prism(grey2, ZT - INLAY, ZT + 1) - prism(green2, ZT - INLAY, ZT + 1)
    return lower, lid, grey, green, (grey2, green2)


def check(lower, lid):
    """Components as boxes: none may intersect the enclosure. Heights above the board."""
    b = lambda x0, y0, x1, y1, h0, h1: cube(x0, y0, ZP + h0, x1, y1, ZP + h1)
    parts = {"board": prism(rrect(0, 0, W, W, 4), ZP0, ZP) - union([cyl(x, y, 2.7, 0, 99) for x, y in HOLES]), "battery holder": b(*PACK, 7, PACK_TOP),
             "button": b(RESET[0] - 3.1, RESET[1] - 3.1, RESET[0] + 3.1, RESET[1] + 3.1, 0, 3.3) + b(RESET[0] - 1.5, RESET[1] - 1.5, RESET[0] + 1.5, RESET[1] + 1.5, 3.3, RESET_H),
             "antenna": b(47.5, 61.4, 57.5, 64.6, 0, 4), "radio module": b(50.4, 42.3, 62.4, 54.3, 0, 2.5),
             "SWD header": b(47.5, 0.5, 57.5, 8.5, 0, 6.5), "battery connector": b(8, 8, 18, 18, 0, 6),
             "relays": b(7, 25.5, 16, 39.5, 0, 5.6) + b(49, 25.5, 58, 39.5, 0, 5.6)}
    for i, (y0, y1, ys) in enumerate(((-2.2, 13.4, 1.5), (W - 13.4, W + 2.2, W - 1.9))):
        parts[f"jack {i + 1}"] = b(JACK_X - 8.2, y0, JACK_X + 8.2, y1, 0.1, JACK_H) + b(JACK_X - 11.3, ys, JACK_X + 11.3, ys + .4, 2.6, 9.4) \
            + b(JACK_X - 6, ys, JACK_X + 6, ys + .4, JACK_H, 16.4)
    bad = [f"{n}/{h}" for n, c in parts.items() for h, g in (("lower part", lower), ("lid", lid)) if (c ^ g).volume() > 1e-6]
    gaps = {n: min(c.min_gap(lower, 5), c.min_gap(lid, 5)) for n, c in parts.items()}
    print("Collisions:", bad or "none")
    print("Smallest distance to the enclosure in mm:", ", ".join(f"{n} {g:.2f}" for n, g in gaps.items()))
    assert not bad


# ---------------------------------------------------------------- Output
def mesh(b):
    me = b.to_mesh()
    return np.asarray(me.vert_properties, dtype=np.float64)[:, :3], np.asarray(me.tri_verts, dtype=np.int64)


def write_stl(path, v, t):
    tri = v[t]; n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    with open(path, "wb") as f:
        f.write(b"cybersnip enclosure".ljust(80, b" ")); f.write(struct.pack("<I", len(t)))
        rec = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        rec["n"], rec["v"] = n, tri; f.write(rec.tobytes())


def write_3mf(path, objs):
    """objs: (name, colour #RRGGBB, v, t)"""
    res = ['<basematerials id="1">' + "".join(f'<base name="{n}" displaycolor="{c}"/>' for n, c, _, _ in objs) + "</basematerials>"]
    items = []
    for i, (n, c, v, t) in enumerate(objs):
        res.append(f'<object id="{i + 2}" name="{n}" type="model" pid="1" pindex="{i}"><mesh><vertices>'
                   + "".join(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in v) + "</vertices><triangles>"
                   + "".join(f'<triangle v1="{a}" v2="{b}" v3="{d}"/>' for a, b, d in t) + "</triangles></mesh></object>")
        items.append(f'<item objectid="{i + 2}"/>')
    model = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             "<resources>" + "".join(res) + "</resources><build>" + "".join(items) + "</build></model>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)


def render(path, scenes, size=(1500, 900)):
    """Simple preview: scenes = list of (bodies [(v, t, colour)], azimuth, elevation); side by side."""
    from PIL import Image
    ss = 2; Wd, Hd = size[0] * ss, size[1] * ss
    img = np.zeros((Hd, Wd, 3)); img[:] = (238, 240, 243)
    zb = np.full((Hd, Wd), -1e9)
    cw = Wd // len(scenes)
    light = np.array([0.35, -0.45, 0.82]); light /= np.linalg.norm(light)
    for si, (bodies, az, el) in enumerate(scenes):
        a, e = math.radians(az), math.radians(el)
        Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        Rx = np.array([[1, 0, 0], [0, math.cos(e), -math.sin(e)], [0, math.sin(e), math.cos(e)]])
        R = Rx @ Rz
        allv = np.vstack([v @ R.T for v, _, _ in bodies])
        lo, hi = allv.min(0), allv.max(0)
        sc = min((cw - 80 * ss) / (hi[0] - lo[0]), (Hd - 80 * ss) / (hi[1] - lo[1]))
        ox = si * cw + cw / 2 - sc * (lo[0] + hi[0]) / 2; oy = Hd / 2 + sc * (lo[1] + hi[1]) / 2
        for v, t, col in bodies:
            p = v @ R.T; X = ox + sc * p[:, 0]; Y = oy - sc * p[:, 1]; Z = p[:, 2]
            tri = p[t]; n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            ln = np.linalg.norm(n, axis=1); ok = (ln > 1e-12) & (n[:, 2] > 0)
            shade = 0.35 + 0.65 * np.clip((n[ok] / ln[ok, None]) @ light, 0, 1)
            for (i0, i1, i2), sh in zip(t[ok], shade):
                x0, x1, x2, y0, y1, y2 = X[i0], X[i1], X[i2], Y[i0], Y[i1], Y[i2]
                xa, xb = max(int(min(x0, x1, x2)), 0), min(int(max(x0, x1, x2)) + 1, Wd - 1)
                ya, yb = max(int(min(y0, y1, y2)), 0), min(int(max(y0, y1, y2)) + 1, Hd - 1)
                if xa > xb or ya > yb: continue
                den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
                if abs(den) < 1e-12: continue
                gx, gy = np.meshgrid(np.arange(xa, xb + 1) + .5, np.arange(ya, yb + 1) + .5)
                w0 = ((y1 - y2) * (gx - x2) + (x2 - x1) * (gy - y2)) / den
                w1 = ((y2 - y0) * (gx - x2) + (x0 - x2) * (gy - y2)) / den
                w2 = 1 - w0 - w1
                z = w0 * Z[i0] + w1 * Z[i1] + w2 * Z[i2]
                sub = zb[ya:yb + 1, xa:xb + 1]
                hit = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (z > sub)
                sub[hit] = z[hit]; img[ya:yb + 1, xa:xb + 1][hit] = np.array(col) * sh
    Image.fromarray(img.clip(0, 255).astype(np.uint8)).resize(size, Image.LANCZOS).save(path)


def main():
    lower, lid, grey, green, flat = build()
    for name, b in (("lower part", lower), ("lid", lid), ("logo grey", grey), ("logo green", green)):
        assert b.status() == m3.Error.NoError and not b.is_empty(), name
    check(lower, lid)
    print(f"Outside {A1 - A0:.1f} x {A1 - A0:.1f} x {ZT:.1f} mm, split plane at {ZP:.1f} mm")
    print(f"Volume: lower part {lower.volume() / 1000:.1f} cm3, lid {lid.volume() / 1000:.1f} cm3, grey {grey.volume():.0f} mm3, green {green.volume():.0f} mm3")
    # flip the lid for printing: top face on the bed
    flip = lambda b: b.rotate((180, 0, 0)).translate((0, W, ZT))
    parts = {"lower-part": mesh(lower), "lid-black": mesh(flip(lid)), "lid-logo-grey": mesh(flip(grey)), "lid-logo-green": mesh(flip(green))}
    for n, (v, t) in parts.items(): write_stl(os.path.join(D, n + ".stl"), v, t)
    off = np.array([A1 - A0 + 10, 0, 0])                 # in the 3MF, lower part and lid lie side by side
    write_3mf(os.path.join(D, "cybersnip-enclosure.3mf"), [
        ("Lower part black", "#1A1A1C", *parts["lower-part"]),
        ("Lid black", "#1A1A1C", parts["lid-black"][0] + off, parts["lid-black"][1]),
        ("Logo grey", "#8A94A6", parts["lid-logo-grey"][0] + off, parts["lid-logo-grey"][1]),
        ("Logo green", "#2BE38F", parts["lid-logo-green"][0] + off, parts["lid-logo-green"][1])])
    K, G, N = (52, 53, 58), (138, 148, 166), (43, 227, 143)
    lv, lt = mesh(lid); gv, gt = mesh(grey); nv, nt = mesh(green); uv, ut = mesh(lower)
    up = np.array([0, 0, 14.0])
    render(os.path.join(D, "preview.png"), [
        ([(uv, ut, K), (lv + up, lt, K), (gv + up, gt, G), (nv + up, nt, N)], -35, -58),
        ([(lv, lt, K), (gv, gt, G), (nv, nt, N)], -90, 0)])
    fl = flip(lid); fv, ft = mesh(fl)
    render(os.path.join(D, "preview-inside.png"), [([(uv, ut, K)], -35, -50), ([(fv, ft, K)], -35, -50)])
    return flat


if __name__ == "__main__":
    main()
