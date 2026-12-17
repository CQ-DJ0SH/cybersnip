"""Erzeugt cybersnip.kicad_pcb: Umriss, Platzierung, Ethernet- und HF-Leitungen, Masseflaechen.
Aufruf mit dem Python von KiCad:  .../python3 gen_pcb.py place   -> Platine + cybersnip.dsn
                                  (Freerouting: dsn -> ses)
                                  .../python3 gen_pcb.py finish  -> Leiterbahnen uebernehmen, Flaechen, Vias"""
import pcbnew, re, sys, os, math
from pcbnew import FromMM as mm, VECTOR2I
D = os.path.dirname(os.path.abspath(__file__)); PCB = f"{D}/cybersnip.kicad_pcb"; TMP = os.environ.get("CS_TMP", D)
FPL = "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints/"
W, H, CX, OX, OY, R = 65.0, 65.0, 32.5, 100.0, 50.0, 4.0
JY = 3.1     # Fuehrungsloecher der Buchsen ab Platinenkante; die Buchse steht 2,3 mm ueber
RX = 21.0   # Abstand der Relais von der Mitte: Auflage fuer das Batteriepack
TW = .30   # einheitliche Leiterbahnbreite; ergibt ca. 50 Ohm bei 0,21 mm Prepreg 7628 und 0,25 mm Abstand zur Masse (2D-Feldrechnung mit Lack)
F, B, I1, I2 = pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu
def P(x, y): return VECTOR2I(mm(OX + x), mm(OY + y))

M = H / 2
PLACE = {  # ref: (x, y, Drehung)
 "J1": (CX, JY, 180), "J2": (CX, H - JY, 0), "K2": (CX - RX, M, 270), "K1": (CX + RX, M, 270),
 "AE1": (52.5, 0, 180), "U1": (56.4, 16.7, 180),
 "C13": (45.82, 7.8, 180), "R11": (46.3, 9.5, 90), "C12": (45.82, 11.2, 180), "C9": (46.5, 15.45, 180),
 "C7": (61.4, 26.1, 270), "C8": (63.2, 26.1, 270),
 "R12": (CX + 7.805, 17.6, 180), "R5": (CX - 6.535, 17.6, 0), "R14": (CX - 7.805, H - 17.6, 0), "R13": (CX + 6.535, H - 17.6, 180),
 "SW2": (12.05, 5.6, 0), "R10": (19.5, 5.2, 180), "C11": (19.5, 8.4, 180),
 "Q2": (CX + 6.6, M - 5, 0), "D4": (CX + 11, M - 5, 180), "R7": (CX + 8.8, M - 1.6, 0),
 "Q1": (CX + 6.6, M + 5, 0), "D3": (CX + 11, M + 5, 180), "R6": (CX + 8.8, M + 1.6, 0),
 "Q4": (CX - 6.6, M - 5, 180), "D6": (CX - 11, M - 5, 0), "R9": (CX - 8.8, M - 1.6, 180),
 "Q3": (CX - 6.6, M + 5, 180), "D5": (CX - 11, M + 5, 0), "R8": (CX - 8.8, M + 1.6, 180),
 "J4": (13.0, 51.8, 180), "F1": (20.3, 55.0, 270), "Q5": (20.2, 60.8, 180), "C5": (14.3, 60.8, 180), "C1": (9.6, 60.8, 180),
 "J3": (52.5, H - 4.2, 90), "TP1": (49.5, 52.0, 0)}

def comps():
    t = open(f"{D}/cybersnip.net", encoding="utf-8").read()
    nets = {}
    for b in re.split(r"\(net\s+\(code", t)[1:]:
        n = re.search(r'\(name "([^"]*)"', b).group(1)
        for a, c in re.findall(r'\(node\s+\(ref "([^"]+)"\)\s*\(pin "([^"]+)"', b): nets[(a, c)] = n
    out = []
    for c in re.split(r"\(comp\s+", t.split("(libparts")[0])[1:]:
        g = lambda p: re.search(p, c).group(1)
        out.append((g(r'\(ref "([^"]+)"'), g(r'\(value "([^"]*)"'), g(r'\(footprint "([^"]*)"'), re.findall(r'\(tstamps "([^"]+)"\)', c)[-1]))
    return out, nets

def track(b, net, pts, layer, w=TW):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if abs(x1 - x2) + abs(y1 - y2) < 1e-6: continue
        t = pcbnew.PCB_TRACK(b); t.SetStart(P(x1, y1)); t.SetEnd(P(x2, y2)); t.SetLayer(layer); t.SetWidth(mm(w)); t.SetNet(net); t.SetLocked(True); b.Add(t)
def via(b, net, x, y, d=.5, h=.3, lock=True):
    v = pcbnew.PCB_VIA(b); v.SetPosition(P(x, y)); v.SetWidth(mm(d)); v.SetDrill(mm(h)); v.SetNet(net); v.SetLocked(lock); b.Add(v)
def shape(b, kind, layer, w, **k):
    s = pcbnew.PCB_SHAPE(b, kind); s.SetLayer(layer); s.SetWidth(mm(w))
    if kind == pcbnew.SHAPE_T_ARC: s.SetArcGeometry(P(*k["a"]), P(*k["m"]), P(*k["e"]))
    else: s.SetStart(P(*k["a"])); s.SetEnd(P(*k["e"]))
    b.Add(s)
def text(b, s, x, y, size=1, layer=pcbnew.F_SilkS, rot=0, thick=None, just=0):
    t = pcbnew.PCB_TEXT(b); t.SetText(s); t.SetPosition(P(x, y)); t.SetLayer(layer); t.SetTextSize(VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(thick or size * .15)); t.SetTextAngleDegrees(rot); t.SetMirrored(layer == pcbnew.B_SilkS); b.Add(t)

def ethernet(b, N):
    s = {p: -2.975 + .85 * (p - 1) for p in range(1, 9)}             # Spuren
    PY, PF = JY + 9.76, JY + 12.8                                     # Pad-Mitte, Beginn des Faechers
    net = lambda side, p: N[f"/ETH_P{p}" if p in (4, 5, 7, 8) else f"/ETH_{side}{p}"]
    X = lambda v: CX + v
    padx = {p: -3.57 + 1.02 * (p - 1) for p in range(1, 9)}
    for p in range(1, 9):                                              # Faecher an beiden Buchsen
        dx = abs(padx[p] - s[p])
        track(b, net("A", p), [(X(padx[p]), PY), (X(padx[p]), PF), (X(s[p]), PF + dx)], F)
        track(b, net("B", p), [(X(-padx[p]), H - PY), (X(-padx[p]), H - PF), (X(-s[p]), H - PF - dx)], F)
    top = lambda p: PF + abs(padx[p] - s[p]); bot = lambda p: H - top(p)
    YC, YS = H / 2, H / 2 + 2.54                                               # COM- und SET-Kontakt
    ch = .6                                                            # Fase an B.Cu-Ecken
    # A-Seite: Buchse oben -> COM (auf B.Cu unter den Relais)
    for p, yl, col, side in ((1, M - 12.8, RX + 1.2, 1), (2, M - 11.9, RX - 1.2, -1), (3, M - 10.8, -RX - 1.2, -1), (6, M - 9.9, -RX + 1.2, 1)):
        n = net("A", p); d = 1 if col > s[p] else -1
        track(b, n, [(X(s[p]), top(p)), (X(s[p]), yl)], F); via(b, n, X(s[p]), yl)
        track(b, n, [(X(s[p]), yl), (X(col) - d * ch, yl), (X(col), yl + ch), (X(col), YC)], B); via(b, n, X(col), YC)
        rc = RX if col > 0 else -RX
        track(b, n, [(X(col), YC), (X(rc + side * 4.78), YC)], F)
    # B-Seite: SET -> Buchse unten
    for p, yl, col, side in ((3, M + 12.6, -RX - 1.2, -1), (6, M + 11.7, -RX + 1.2, 1), (2, M + 11, RX - 1.2, -1), (1, M + 11.9, RX + 1.2, 1)):
        n = net("B", p); t = -s[p]; d = 1 if t > col else -1
        rc = RX if col > 0 else -RX
        track(b, n, [(X(rc + side * 4.78), YS), (X(col), YS)], F); via(b, n, X(col), YS)
        track(b, n, [(X(col), YS), (X(col), yl - ch), (X(col) + d * ch, yl), (X(t), yl)], B); via(b, n, X(t), yl)
        track(b, n, [(X(t), yl), (X(t), bot(p))], F)
    # direkte Paare 4/5 und 7/8
    for p, c, yd, yl in ((4, -1.275, M - 10.1, M + 10.8), (5, -.425, M - 9.75, None), (7, .425, M - 9.4, M + 9), (8, 1.275, M - 9.05, M + 9.9)):
        n = net("A", p); dx = abs(s[p] - c)
        pts = [(X(s[p]), top(p)), (X(s[p]), yd), (X(c), yd + dx)]
        if yl is None: track(b, n, pts + [(X(c), bot(p))], F); continue
        track(b, n, pts + [(X(c), yl)], F); via(b, n, X(c), yl)
        track(b, n, [(X(c), yl), (X(-s[p]), yl)], B); via(b, n, X(-s[p]), yl)
        track(b, n, [(X(-s[p]), yl), (X(-s[p]), bot(p))], F)

def shield(b, N):
    """Beide Schirm-Pads jeder Buchse fest verbinden."""
    pts = [(-9.0775, JY), (-9.0775, 5.6), (-8.2775, 6.4), (8.2775, 6.4), (9.0775, 5.6), (9.0775, JY)]
    track(b, N["/SHIELD"], [(CX + x, y) for x, y in pts], F); track(b, N["/SHIELD"], [(CX + x, H - y) for x, y in pts], F)

def batt(b, N):
    """+BATT an beiden Relais: Spulen-Plus Pin 1 und 10 direkt verbinden."""
    for rc in (RX, -RX): track(b, N["+BATT"], [(CX + rc - 4.78, H / 2 - 5.08), (CX + rc + 4.78, H / 2 - 5.08)], F)

def nrst(b, N):
    """Reset: Taster oben links auf der Rueckseite unter J1 hindurch zum Modul."""
    n = N["/NRST"]; x, y = PLACE["SW2"][:2]; y -= 2.25
    track(b, n, [(x - 3.975, y), (x + 3.975, y)], F); via(b, n, 13, y)
    track(b, n, [(13, y), (13, 6.5), (13.7, 7.2), (40.2, 7.2), (48.45, 15.45)], B); via(b, n, 48.45, 15.45)
    track(b, n, [(47.275, 15.45), (50.4, 15.45)], F)

def rf(b, N):
    x = 46.3
    track(b, N["/RF"], [(50.4, 12.95), (x + .8, 12.95), (x, 12.15), (x, 9.98)], F)
    track(b, N["/ANT"], [(x, 9.02), (x, 3.675), (x + .8, 2.875), (47.7, 2.875)], F)

def fanout(b, gnd):
    """Jedes Masse-Pad bekommt ein eigenes Via zur Innenlage, bevor der Autorouter laeuft."""
    allp = list(b.GetPads()); n = 0
    for p in allp:
        if p.GetNetCode() != gnd.GetNetCode() or p.GetParentFootprint().GetReference() == "AE1": continue
        bb = p.GetBoundingBox(); cx, cy = pcbnew.ToMM(p.GetPosition().x) - OX, pcbnew.ToMM(p.GetPosition().y) - OY
        hw, hh = pcbnew.ToMM(bb.GetWidth()) / 2 + .4, pcbnew.ToMM(bb.GetHeight()) / 2 + .4
        fp = p.GetParentFootprint().GetPosition(); fx, fy = pcbnew.ToMM(fp.x) - OX, pcbnew.ToMM(fp.y) - OY
        c = [(cx + u * hw, cy + v * hh) for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1))] + [(cx + u * (hw + .5), cy + v * (hh + .5)) for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        for x, y in c:
            if not (.8 < x < W - .8 and .8 < y < H - .8): continue
            ci = pcbnew.SHAPE_CIRCLE(P(x, y), mm(.25))
            if any(q.GetEffectiveShape(F if q.IsOnLayer(F) else B).Collide(ci, mm(.3)) for q in allp if q is not p and q.GetNetCode() != gnd.GetNetCode()): continue
            if any(t.GetEffectiveShape(F).Collide(ci, mm(.5 if "/ETH" in t.GetNetname() else .25)) for t in b.GetTracks()): continue
            via(b, gnd, x, y); track(b, gnd, [(cx, cy), (x, y)], F); n += 1; break
        else: print("kein Via-Platz:", p.GetParentFootprint().GetReference(), p.GetNumber())
    print("platziert: Pad-Vias", n)

def zone(b, net, layer, clr=.25, prio=0):
    z = pcbnew.ZONE(b); z.SetLayer(layer); z.SetNet(net); z.SetLocalClearance(mm(clr)); z.SetMinThickness(mm(.2)); z.SetAssignedPriority(prio)
    z.SetThermalReliefGap(mm(.25)); z.SetThermalReliefSpokeWidth(mm(.3)); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline(); o.NewOutline()
    for x, y in ((.4, .4), (W - .4, .4), (W - .4, H - .4), (.4, H - .4)): o.Append(P(x, y))
    b.Add(z); return z

def place():
    b = pcbnew.NewBoard(PCB); b.SetCopperLayerCount(4)
    for l in (I1, I2): b.SetLayerType(l, pcbnew.LT_POWER)
    ds = b.GetDesignSettings(); ds.SetBoardThickness(mm(1.6)); ds.m_TrackMinWidth = mm(.15); ds.m_ViasMinSize = mm(.45); ds.m_MinThroughDrill = mm(.25)
    ds.m_CopperEdgeClearance = mm(.3); ds.m_HoleClearance = mm(.25); ds.m_HoleToHoleMin = mm(.25); ds.m_MinClearance = mm(.15)
    ns = ds.m_NetSettings
    def cls(c, w, cl, vd=.5, vh=.3): c.SetTrackWidth(mm(w)); c.SetClearance(mm(cl)); c.SetViaDiameter(mm(vd)); c.SetViaDrill(mm(vh))
    cls(ns.GetDefaultNetclass(), TW, .18)
    for name, w, cl, pats in (("ETH", TW, .3, ["/ETH_*"]), ("RF50", TW, .2, ["/RF", "/ANT"]),
                              ("PWR", TW, .2, ["+BATT", "/VBAT_*", "/K?_*_D", "/SHIELD"])):
        c = pcbnew.NETCLASS(name); cls(c, w, cl); ns.SetNetclass(name, c)
        for p in pats: ns.SetNetclassPatternAssignment(p, name)
    cs, nets = comps(); N = {}
    for n in sorted(set(nets.values())):
        x = pcbnew.NETINFO_ITEM(b, n); b.Add(x); N[n] = x
    assert {c[0] for c in cs} == set(PLACE), {c[0] for c in cs} ^ set(PLACE)
    for ref, val, fpid, ts in cs:
        lib, name = fpid.split(":"); fp = pcbnew.FootprintLoad(f"{D}/{lib}.pretty" if lib == "cybersnip" else f"{FPL}{lib}.pretty", name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name)); fp.SetReference(ref); fp.SetValue(val); fp.SetPath(pcbnew.KIID_PATH("/" + ts))
        b.Add(fp); x, y, r = PLACE[ref]; fp.SetPosition(P(x, y)); fp.SetOrientationDegrees(r)
        for p in fp.Pads():
            n = nets.get((ref, p.GetNumber()))
            if n: p.SetNet(N[n])
        if val == "DNP": fp.SetDNP(True)
        t = fp.Reference(); t.SetTextSize(VECTOR2I(mm(.8), mm(.8))); t.SetTextThickness(mm(.13))
    for i, (x, y) in enumerate(((4, 4), (W - 4, 4), (4, H - 4), (W - 4, H - 4))):
        fp = pcbnew.FootprintLoad(FPL + "MountingHole.pretty", "MountingHole_2.7mm_M2.5"); fp.SetFPID(pcbnew.LIB_ID("MountingHole", "MountingHole_2.7mm_M2.5")); fp.SetReference(f"H{i+1}"); b.Add(fp); fp.SetPosition(P(x, y))
        fp.Reference().SetVisible(False); fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_BOARD_ONLY)
    E = pcbnew.Edge_Cuts; S = pcbnew.SHAPE_T_SEGMENT; q = R * (1 - math.sqrt(.5))
    for a, e in (((R, 0), (W - R, 0)), ((W, R), (W, H - R)), ((W - R, H), (R, H)), ((0, H - R), (0, R))): shape(b, S, E, .1, a=a, e=e)
    for a, m, e in (((0, R), (q, q), (R, 0)), ((W - R, 0), (W - q, q), (W, R)), ((W, H - R), (W - q, H - q), (W - R, H)), ((R, H), (q, H - q), (0, H - R))):
        shape(b, pcbnew.SHAPE_T_ARC, E, .1, a=a, m=m, e=e)
    shape(b, pcbnew.SHAPE_T_RECT, pcbnew.Dwgs_User, .15, a=(CX - 29.1, H / 2 - 16), e=(CX + 29.1, H / 2 + 16))
    text(b, "Batteriepack 2xAA (58,2 x 32 mm), liegt auf den Relais K1 und K2", CX, H / 2 - 17, 1, pcbnew.Dwgs_User)
    ethernet(b, N); rf(b, N); shield(b, N); batt(b, N); nrst(b, N); fanout(b, N["GND"])
    for l in (I1, I2): zone(b, N["GND"], l)
    for x1, y1, x2, y2 in ((0, 0, .45, H), (W - .45, 0, W, H), (0, 0, 45.9, .45), (58.9, 0, W, .45), (0, H - .45, W, H), (44.9, 5, 49, 13.6)):   # nur fuer den Autorouter
        z = pcbnew.ZONE(b); z.SetIsRuleArea(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
        z.SetLayerSet(pcbnew.LSET.AllCuMask(4)); z.SetZoneName("RAND"); o = z.Outline(); o.NewOutline(); b.Add(z)
        for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)): o.Append(P(x, y))
    m = pcbnew.FP_3DMODEL(); m.m_Filename = "${KIPRJMOD}/3d/Batteriepack.wrl"; m.m_Offset.x = CX - 4; m.m_Offset.y = -(H / 2 - 4); m.m_Offset.z = -1.35
    b.FindFootprintByReference("H1").Models().push_back(m)             # Pack nur fuer die 3D-Ansicht
    b.BuildConnectivity(); pcbnew.SaveBoard(PCB, b)
    print("platziert:", len(cs), "Bauteile; DSN:", pcbnew.ExportSpecctraDSN(b, f"{TMP}/cybersnip.dsn"))

def stitch(b, gnd):
    """Masse-Vias: Zaun um die Antennenfreiflaeche und entlang der HF-Leitung, sonst Raster; nur wo Platz ist."""
    ax = 52.5
    cand = [(ax + s * 5.95, y) for s in (-1, 1) for y in (.9, 2, 3.2, 4.4, 5.6, 6.8, 8.0)] + [(ax - 5.4 + 1.2 * i, 8.8) for i in range(10)]
    cand += [(x, y) for x in (45.1, 47.5) for y in (5, 6.3, 10.3, 12.4, 13.6)] + [(1.2 + 3.18 * i, 1.2 + 3.2 * j) for i in range(20) for j in range(int((H - 1.2) / 3.2) + 1)]
    pads = [(p, p.GetNetCode()) for p in b.GetPads()]; trk = list(b.GetTracks()); done = []; gc = gnd.GetNetCode()
    edge = lambda x, y: min(x, y, W - x, H - y)
    for x, y in cand:
        if edge(x, y) < .75 or (47.1 - .3 < x < 57.9 + .3 and y < 8.25 + .3): continue
        if any(math.hypot(x - cx, y - cy) < 3.6 for cx in (4, W - 4) for cy in (4, H - 4)): continue
        if (x < R or x > W - R) and (y < R or y > H - R): continue     # gerundete Ecken
        pt = P(x, y); c = pcbnew.SHAPE_CIRCLE(pt, mm(.25)); ok = all(math.hypot(x - u, y - v) > .9 for u, v in done)
        for p, n in pads:
            if not ok: break
            if p.GetEffectiveShape(F if p.IsOnLayer(F) else B).Collide(c, mm(.25)) or (p.HasHole() and p.GetEffectiveHoleShape().Collide(c, mm(.3))): ok = False
        for t in trk:
            if not ok: break
            eth = "/ETH" in t.GetNetname()
            if t.GetEffectiveShape(F).Collide(c, mm(.5 if eth else .05 if t.GetNetCode() == gc and t.Type() != pcbnew.PCB_VIA_T else .25)): ok = False
        if ok: via(b, gnd, x, y, lock=False); done.append((x, y))
    print("Masse-Vias:", len(done))

REFS = {"C7": (61.4, 28.5, 0), "C8": (63.2, 28.5, 0), "J3": (50.7, H - 8.6, 0), "J4": (13.0, 57.9, 0), "R12": (CX + 7.8, 19.1, 0), "R5": (CX - 6.5, 19.1, 0), "R13": (CX + 6.5, H - 19.1, 0), "R14": (CX - 7.8, H - 19.1, 0), "R10": (19.5, 3.3, 0), "C13": (48.5, 7.1, 0), "R11": (48.3, 9.6, 0), "C12": (48.2, 11.2, 0)}
def silk(b):
    for r, (x, y, a) in REFS.items():
        t = b.FindFootprintByReference(r).Reference(); t.SetPosition(P(x, y)); t.SetTextAngleDegrees(a); t.SetKeepUpright(True); t.SetTextSize(VECTOR2I(mm(.8), mm(.8))); t.SetTextThickness(mm(.12))
    for r, dy in (("J1", 5.6), ("J2", H - 5.6)): b.FindFootprintByReference(r).Reference().SetPosition(P(CX, dy))
    text(b, "cybersnip", 12.6, 13.2, 1.9, thick=.3); text(b, "Rev. 1.0", 12.6, 15.6, 1)
    text(b, "OBEN", CX, 7.8, 1); text(b, "UNTEN", CX, H - 7.8, 1)
    jx, jy = PLACE["J4"][:2]; text(b, "+", jx + 2.4, jy + 3.7, 1.2); text(b, "-", jx - 2.4, jy + 3.7, 1.2); text(b, "2xAA 3V", 5.6, 55.6, .8)
    x, y = PLACE["SW2"][:2]; text(b, "RESET", x, y + 4.4, .9)
    x, y = PLACE["J3"][:2]; text(b, "SWD", x + 1.5, y - 4.4, .9); text(b, "1", x - 5.2, y + 2, .9)
    for x, y, s in ((CX - 10.2, 17.6, "GN"), (CX + 10.5, 19.1, "GE"), (CX - 11.5, H - 17.6, "GE"), (CX + 9.2, H - 17.6, "GN")): text(b, s, x, y, .8)
    text(b, "cybersnip Rev. 1.0", CX, H - 7, 1.6, pcbnew.B_SilkS)

def finish():
    b = pcbnew.LoadBoard(PCB); print("SES:", pcbnew.ImportSpecctraSES(b, f"{TMP}/cybersnip.ses")); N = b.GetNetsByName()
    for z in [z for z in b.Zones() if z.GetZoneName() == "RAND"]: b.Delete(z)
    for l in (F, B): zone(b, N["GND"], l, .25)
    stitch(b, N["GND"]); silk(b)
    b.BuildConnectivity(); pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(PCB, b)
    cu = lambda n, t: f'(layer "{n}" (type "copper") (thickness {t}))'
    di = lambda i, k, t, e, m: f'(layer "dielectric {i}" (type "{k}") (thickness {t}) (material "{m}") (epsilon_r {e}) (loss_tangent 0.02))'
    ma = lambda n: f'(layer "{n}" (type "{"Top" if n[0] == "F" else "Bottom"} Solder Mask") (thickness 0.02))'
    st = "(stackup " + " ".join([ma("F.Mask"), cu("F.Cu", .035), di(1, "prepreg", .2104, 4.4, "7628"), cu("In1.Cu", .0152), di(2, "core", 1.065, 4.6, "FR4"),
         cu("In2.Cu", .0152), di(3, "prepreg", .2104, 4.4, "7628"), cu("B.Cu", .035), ma("B.Mask")]) + ' (copper_finish "ENIG") (dielectric_constraints yes))'
    t = open(PCB, encoding="utf-8").read(); assert "(stackup" not in t; open(PCB, "w", encoding="utf-8").write(t.replace("(setup", "(setup " + st, 1))
{"place": place, "finish": finish}[sys.argv[1]]()
