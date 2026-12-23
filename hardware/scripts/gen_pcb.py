"""
Emit hardware/blueaudio-puck.kicad_pcb: netlist from design.py, positions and
labels from layout.py, copper from route.py.

Run it with a Python that can import pcbnew. On Windows and macOS that is the
one inside KiCad; on Linux the system one usually works:

    "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" gen_pcb.py

The finished copper is kept in routes.json next to the scripts, with a
fingerprint of the geometry it was made for. While the netlist, placement and
widths are unchanged the board is rebuilt from it in a second. Change any of
them and the router runs again (a few minutes) and rewrites the file.
"""

import hashlib
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import design
import gen_schematic
import kisym
import layout
import route

try:
    import pcbnew
except ImportError:                                        # pragma: no cover
    raise SystemExit("run this with KiCad's own Python -- pcbnew is not "
                     "importable from this one")

OUT = os.path.normpath(os.path.join(HERE, "..", "blueaudio-puck.kicad_pcb"))
ROUTES = os.path.join(HERE, "routes.json")

W, H = design.BOARD["width_mm"], design.BOARD["height_mm"]
RADIUS = design.BOARD["corner_radius_mm"]
INSET = design.BOARD["mounting_inset_mm"]
HOLES = [(INSET, INSET), (W - INSET, INSET), (INSET, H - INSET), (W - INSET, H - INSET)]

F, B = pcbnew.F_Cu, pcbnew.B_Cu
FSILK, BSILK = pcbnew.F_SilkS, pcbnew.B_SilkS


def mm(v):
    return pcbnew.FromMM(float(v))


def vec(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def to_mm(v):
    return pcbnew.ToMM(v)


def box_of(item):
    b = item.GetBoundingBox()
    return (to_mm(b.GetLeft()), to_mm(b.GetTop()), to_mm(b.GetRight()), to_mm(b.GetBottom()))


def hits(a, b, gap=0.0):
    return (a[0] < b[2] + gap and b[0] < a[2] + gap
            and a[1] < b[3] + gap and b[1] < a[3] + gap)


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

def line(board, a, b, layer, width):
    seg = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
    seg.SetStart(vec(*a))
    seg.SetEnd(vec(*b))
    seg.SetLayer(layer)
    seg.SetWidth(mm(width))
    board.Add(seg)
    return seg


def arc(board, centre, radius, start_deg, layer, width, sweep=90):
    """An arc given by angles, its ends rounded exactly like line() ends."""
    pts = []
    for k in (0.0, 0.5, 1.0):
        a = math.radians(start_deg + sweep * k)
        pts.append(vec(round(centre[0] + radius * math.cos(a), 6),
                       round(centre[1] + radius * math.sin(a), 6)))
    shape = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
    shape.SetArcGeometry(*pts)
    shape.SetLayer(layer)
    shape.SetWidth(mm(width))
    board.Add(shape)
    return shape


def add_outline(board):
    """
    Rounded square with the lead notch. Every arc end is computed from the same
    round numbers as the line it meets, so the outline closes exactly.
    """
    x0, y0, x1, y1, r = layout.NOTCH
    R = RADIUS
    E = pcbnew.Edge_Cuts
    for a, b in [((R, 0), (W - R, 0)), ((W, R), (W, H - R)), ((W - R, H), (R, H)),
                 ((0, H - R), (0, y1)), ((0, y1), (x1 - r, y1)),
                 ((x1, y1 - r), (x1, y0 + r)), ((x1 - r, y0), (0, y0)),
                 ((0, y0), (0, R))]:
        line(board, a, b, E, 0.1)
    arc(board, (R, R), R, 180, E, 0.1)
    arc(board, (W - R, R), R, 270, E, 0.1)
    arc(board, (W - R, H - R), R, 0, E, 0.1)
    arc(board, (R, H - R), R, 90, E, 0.1)
    arc(board, (x1 - r, y0 + r), r, 270, E, 0.1)
    arc(board, (x1 - r, y1 - r), r, 0, E, 0.1)


# ---------------------------------------------------------------------------
# Footprints
# ---------------------------------------------------------------------------

def load_footprint(spec):
    lib, name = spec.split(":", 1)
    path = os.path.join(kisym.KICAD_SHARE, "footprints", lib + ".pretty")
    fp = pcbnew.FootprintLoad(path, name)
    if fp is None:
        raise SystemExit("footprint not found: %s" % spec)
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    return fp


def add_footprints(board):
    nets = {}
    for name in sorted(design.NETS):
        # Local labels on the root sheet are named "/LABEL" by Eeschema, so the
        # board uses the same and "Update PCB from Schematic" finds no changes.
        item = pcbnew.NETINFO_ITEM(board, "/" + name)
        board.Add(item)
        nets[name] = item

    mapping = design.pin_to_net()
    no_connect = set(design.NO_CONNECT)
    lost = []
    for ref in sorted(design.PARTS):
        lib, sym, spec, value, _desc = design.PARTS[ref]
        names = {p["number"]: p["name"] for p in kisym.pins(lib, sym)}
        fp = load_footprint(spec)
        fp.SetReference(ref)
        fp.SetValue(value)
        x, y, rot = layout.PLACEMENT[ref]
        fp.SetPosition(vec(x, y))
        fp.SetOrientationDegrees(rot)
        fp.SetPath(pcbnew.KIID_PATH("/" + gen_schematic.uid("sym/" + ref)))
        fp.SetSheetname("/")
        fp.SetSheetfile("blueaudio-puck.kicad_sch")
        board.Add(fp)
        for pad in fp.Pads():
            number = pad.GetNumber()
            net = mapping.get((ref, number))
            if net is not None:
                pad.SetNet(nets[net])
            elif (ref, number) in no_connect:
                # Eeschema gives each unused pin a net of its own; match it.
                pin = names[number].replace("/", "{slash}")
                alone = pcbnew.NETINFO_ITEM(
                    board, "unconnected-(%s-%s-Pad%s)" % (ref, pin, number))
                board.Add(alone)
                pad.SetNet(alone)
            elif number:
                lost.append("%s pad %s" % (ref, number))
            if net == "GND" and (ref in ("U1", "U2", "U3", "U4", "U5")):
                # Join the pour solid: heat leaves the regulators this way, and
                # the module and DAC pads are too tightly packed for spokes.
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    if lost:
        raise SystemExit("pads with no net and no no-connect: %s" % lost)

    for i, (x, y) in enumerate(HOLES):
        fp = load_footprint("MountingHole:MountingHole_2.2mm_M2")
        fp.SetReference("H%d" % (i + 1))
        fp.SetValue("M2")
        fp.SetPosition(vec(x, y))
        fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES
                         | pcbnew.FP_BOARD_ONLY)
        fp.Reference().SetVisible(False)
        board.Add(fp)
    return nets


def assert_no_overlap(board):
    """Courtyards must not intersect."""
    polys = [(fp.GetReference(), fp.GetCourtyard(pcbnew.F_CrtYd))
             for fp in board.GetFootprints()]
    clashes = []
    for i, (a, pa) in enumerate(polys):
        for b, pb in polys[:i]:
            both = pcbnew.SHAPE_POLY_SET(pa)
            both.BooleanIntersection(pb)
            if abs(both.Area()) > 0:
                clashes.append("%s and %s" % (a, b))
    if clashes:
        raise SystemExit("courtyards overlap: %s" % "; ".join(clashes))


# ---------------------------------------------------------------------------
# Copper
# ---------------------------------------------------------------------------

def routing_problem(board):
    """Describe the placed board to route.py in plain numbers."""
    pads, seen = [], {}
    by_net = {}
    fanout = []
    for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        for pad in fp.Pads():
            pos, size, drill = pad.GetPosition(), pad.GetSize(), pad.GetDrillSize()
            hw, hh = to_mm(size.x) / 2, to_mm(size.y) / 2
            dw, dh = to_mm(drill.x), to_mm(drill.y)
            if round(pad.GetOrientationDegrees()) % 180 == 90:
                hw, hh, dw, dh = hh, hw, dh, dw
            shape = pad.GetShape()
            if shape in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL):
                r = min(hw, hh)
            elif shape == pcbnew.PAD_SHAPE_ROUNDRECT:
                r = to_mm(pad.GetRoundRectCornerRadius())
            else:
                r = 0.0
            npth = pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
            net = pad.GetNetname()
            net = net[1:] if net.startswith("/") else (net or None)
            thru = npth or pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
            item = {"net": net, "x": round(to_mm(pos.x), 4), "y": round(to_mm(pos.y), 4),
                    "hw": round(hw, 4), "hh": round(hh, 4), "r": round(r, 4),
                    "top": bool(thru or pad.IsOnLayer(F)), "bottom": bool(thru or pad.IsOnLayer(B)),
                    "npth": npth, "drill": [dw, dh] if dw else None}
            # A1 and B12 of the USB connector are one pad drawn twice.
            key = (item["net"], item["x"], item["y"], item["hw"], item["hh"], item["top"])
            if key in seen:
                continue
            seen[key] = len(pads)
            pads.append(item)
            index = len(pads) - 1
            if net == "GND":
                if not thru and fp.GetReference() != "U1" or (
                        fp.GetReference() == "U1" and pad.GetNumber() != "39"):
                    fanout.append(index)
            elif net in design.NETS:
                by_net.setdefault(net, []).append(index)

    nets = {}
    for name, pins in sorted(by_net.items()):
        width, neck = layout.WIDTHS.get(name, (layout.SIGNAL_WIDTH, layout.SIGNAL_NECK))
        nets[name] = {"width": width, "neck": neck, "pins": pins,
                      "dive": layout.DIVE.get(name, 1.0),
                      "priority": layout.PRIORITY.get(name, 0)}

    # Reserved strips look like copper of their own net: open to it, closed to
    # everyone else.
    for net, (x0, y0, x1, y1) in layout.RESERVED:
        pads.append({"net": net, "x": (x0 + x1) / 2, "y": (y0 + y1) / 2,
                     "hw": (x1 - x0) / 2, "hh": (y1 - y0) / 2, "r": 0.0,
                     "top": True, "bottom": False, "npth": False, "drill": None})

    keepouts = [{"kind": "circle", "layers": "FB", "x": x, "y": y,
                 "r": layout.HOLE_CLEAR_RADIUS} for x, y in HOLES]
    keepouts += [{"kind": "rect", "layers": "F", "box": list(b)} for b in layout.TOP_KEEPOUTS]
    return {"size": [W, H], "radius": RADIUS, "notch": list(layout.NOTCH[:4]),
            "pads": pads, "keepouts": keepouts, "nets": nets, "fanout": fanout}


def stitch_spots():
    """Where extra ground vias are wanted, best first: (x, y, own spacing)."""
    spots = []
    for (x0, y0, x1, y1), pitch in layout.HEAT_VIAS:
        n = int((x1 - x0) / 0.3)
        m = int((y1 - y0) / 0.3)
        spots += [(x0 + 0.3 * i, y0 + 0.3 * j, pitch)
                  for i in range(n + 1) for j in range(m + 1)]
    # A ring just inside the edge, then a loose grid.
    p = layout.STITCH_PITCH
    ring = 1.4
    step = 0.5
    k = ring
    while k <= W - ring:
        spots += [(k, ring, p), (k, H - ring, p), (ring, k, p), (W - ring, k, p)]
        k += step
    y = 3.0
    while y < H - 2:
        x = 3.0
        while x < W - 2:
            spots.append((x, y, p))
            x += 1.0
        y += 1.0
    return [(round(x, 1), round(y, 1), g) for x, y, g in spots]


def copper(board):
    problem = routing_problem(board)
    spots = stitch_spots()
    with open(os.path.join(HERE, "route.py"), "rb") as fh:
        code = fh.read().replace(b"\r\n", b"\n")
    stamp = hashlib.sha256(json.dumps([problem, spots], sort_keys=True).encode()
                           + code).hexdigest()
    if os.path.exists(ROUTES):
        with open(ROUTES, encoding="utf-8") as fh:
            saved = json.load(fh)
        if saved["fingerprint"] == stamp:
            print("  copper from routes.json")
            return saved
    print("  routing %d nets and %d ground pads" % (len(problem["nets"]), len(problem["fanout"])))
    router = route.Router(problem)
    router.solve()
    result = router.result()
    result["vias"] += router.stitch("GND", spots, layout.STITCH_PITCH)
    result["fingerprint"] = stamp
    with open(ROUTES, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"fingerprint": "%s",\n"tracks": [\n%s\n],\n"vias": [\n%s\n]}\n' % (
            stamp, ",\n".join(json.dumps(t) for t in result["tracks"]),
            ",\n".join(json.dumps(v) for v in result["vias"])))
    return result


def add_copper(board, nets, routes):
    for net, layer, width, x1, y1, x2, y2 in routes["tracks"]:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(vec(x1, y1))
        t.SetEnd(vec(x2, y2))
        t.SetWidth(mm(width))
        t.SetLayer(F if layer == "F" else B)
        t.SetNet(nets[net])
        board.Add(t)
    for net, x, y in routes["vias"]:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(vec(x, y))
        v.SetWidth(mm(route.VIA_DIA))
        v.SetDrill(mm(route.VIA_DRILL))
        v.SetNet(nets[net])
        board.Add(v)


def add_zones(board, nets):
    """Ground on both layers, and bare board round the mounting screws."""
    for layer, name in ((F, "GND top"), (B, "GND plane")):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(nets["GND"])
        z.SetZoneName(name)
        z.SetLocalClearance(mm(0.2))
        z.SetMinThickness(mm(0.2))
        # Spokes, so an iron can still melt a joint that sits in the plane.
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.4))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for x, y in ((0, 0), (W, 0), (W, H), (0, H)):
            o.Append(mm(x), mm(y))
        board.Add(z)
    for x, y in HOLES:
        k = pcbnew.ZONE(board)
        k.SetIsRuleArea(True)
        k.SetZoneName("screw head")
        k.SetLayerSet(pcbnew.LSET.AllCuMask(2))
        k.SetDoNotAllowZoneFills(True)
        k.SetDoNotAllowTracks(True)
        k.SetDoNotAllowVias(True)
        k.SetDoNotAllowPads(False)
        k.SetDoNotAllowFootprints(False)
        o = k.Outline()
        o.NewOutline()
        for i in range(48):
            a = 2 * math.pi * i / 48
            o.Append(mm(x + layout.HOLE_CLEAR_RADIUS * math.cos(a)),
                     mm(y + layout.HOLE_CLEAR_RADIUS * math.sin(a)))
        board.Add(k)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


# ---------------------------------------------------------------------------
# Silkscreen
# ---------------------------------------------------------------------------

def tight(text):
    """The ink's own box: KiCad's allows for descenders that capitals lack."""
    b = box_of(text)
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    ink = to_mm(text.GetTextHeight() + text.GetTextThickness())
    if round(text.GetTextAngleDegrees()) % 180 == 90:
        return (cx - ink / 2, b[1], cx + ink / 2, b[3])
    return (b[0], cy - ink / 2, b[2], cy + ink / 2)


def style(text, height, stroke=None):
    text.SetTextSize(pcbnew.VECTOR2I(mm(height), mm(height)))
    text.SetTextThickness(mm(stroke or max(0.15, round(height * 0.15, 2))))


def add_label(board, spec, layer):
    words, x, y, height, rot, just = spec
    t = pcbnew.PCB_TEXT(board)
    t.SetText(words)
    t.SetLayer(layer)
    style(t, height)
    t.SetPosition(vec(x, y))
    t.SetTextAngleDegrees(rot)
    back = layer == BSILK
    t.SetMirrored(back)
    side = {"c": pcbnew.GR_TEXT_H_ALIGN_CENTER, "l": pcbnew.GR_TEXT_H_ALIGN_LEFT,
            "r": pcbnew.GR_TEXT_H_ALIGN_RIGHT}
    if back and just in "lr":
        just = "l" if just == "r" else "r"
    t.SetHorizJustify(side[just])
    board.Add(t)
    return t


def add_mark(board, x, y, r, side):
    layer = FSILK if side == "F" else BSILK
    ring = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_CIRCLE)
    ring.SetCenter(vec(x, y))
    ring.SetEnd(vec(x + r, y))
    ring.SetLayer(layer)
    ring.SetWidth(mm(max(0.2, r * 0.07)))
    board.Add(ring)
    out = [ring]
    if r > 5:
        inner = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_CIRCLE)
        inner.SetCenter(vec(x, y))
        inner.SetEnd(vec(x + r * 0.86, y))
        inner.SetLayer(layer)
        inner.SetWidth(mm(0.2))
        board.Add(inner)
        out.append(inner)
    bars = layout.MARK_BARS
    pitch = r * 1.2 / (len(bars) - 1)
    for i, level in enumerate(bars):
        bx = x + (i - (len(bars) - 1) / 2) * pitch * (1 if side == "F" else -1)
        half = r * 0.5 * level
        out.append(line(board, (bx, y - half), (bx, y + half), layer,
                        max(0.18, round(pitch * 0.5, 2))))
    return out


def trim_edge_silk(board):
    """
    Drop or shorten footprint silkscreen that falls off the board: the USB
    connector's outline runs past the edge by design.
    """
    margin = 0.05
    for fp in board.GetFootprints():
        for item in list(fp.GraphicalItems()):
            if item.GetLayer() != FSILK or not isinstance(item, pcbnew.PCB_SHAPE):
                continue
            x0, y0, x1, y1 = box_of(item)
            if x0 >= margin and y0 >= margin and x1 <= W - margin and y1 <= H - margin:
                continue
            if item.GetShape() == pcbnew.SHAPE_T_SEGMENT:
                # Shorten a line that crosses the rim; delete one along it.
                a, b = item.GetStart(), item.GetEnd()
                lim = margin + 0.06
                ax, ay = to_mm(a.x), to_mm(a.y)
                bx, by = to_mm(b.x), to_mm(b.y)
                cx, cy = min(max(ax, lim), W - lim), min(max(ay, lim), H - lim)
                dx, dy = min(max(bx, lim), W - lim), min(max(by, lim), H - lim)
                horizontal = abs(ay - by) < 1e-3 and cy == ay
                vertical = abs(ax - bx) < 1e-3 and cx == ax
                if (horizontal or vertical) and math.hypot(cx - dx, cy - dy) > 0.4:
                    item.SetStart(vec(cx, cy))
                    item.SetEnd(vec(dx, dy))
                    continue
            fp.Remove(item)


def add_border(board, layer, blockers):
    """A rounded line inside the edge, broken wherever something is in its way."""
    d = layout.BORDER_INSET
    w = layout.BORDER_WIDTH
    x0, y0, x1, y1, _r = layout.NOTCH
    gap = 0.2 + w / 2
    stop = blockers + [(x0 - 1, y0 - 0.55, x1, y1 + 0.55)]

    def run(fixed, horizontal):
        lo, hi = RADIUS, (W if horizontal else H) - RADIUS
        cuts = []
        for bx0, by0, bx1, by1 in stop:
            a0, a1, c0, c1 = (bx0, bx1, by0, by1) if horizontal else (by0, by1, bx0, bx1)
            if c0 - gap < fixed < c1 + gap:
                cuts.append((a0 - gap, a1 + gap))
        at = lo
        for c0, c1 in sorted(cuts) + [(hi, hi)]:
            if c0 - at > 0.8 or (c0 >= hi and hi - at > 0.8):
                end = min(c0, hi)
                a, b = ((at, fixed), (end, fixed)) if horizontal else ((fixed, at), (fixed, end))
                line(board, a, b, layer, w)
            at = max(at, c1)

    run(d, True)
    run(H - d, True)
    run(d, False)
    run(W - d, False)
    r = RADIUS - d
    for (cx, cy), a in zip(((RADIUS, RADIUS), (W - RADIUS, RADIUS),
                            (W - RADIUS, H - RADIUS), (RADIUS, H - RADIUS)),
                           (180, 270, 0, 90)):
        arc(board, (cx, cy), r, a, layer, w)


def pad_boxes(board, back=False):
    out = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if back and not pad.HasHole():
                continue
            out.append(box_of(pad))
    return out


def place_references(board, taken):
    """
    Put each part's reference beside it, clear of pads, bodies, other text and
    the edge. Tries 1.0 mm first, then 0.8 mm where parts sit too close.
    """
    pads = pad_boxes(board)
    bodies = {}
    silk = list(taken)
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        poly = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        fab = [box_of(g) for g in fp.GraphicalItems()
               if g.GetLayer() == pcbnew.F_Fab and isinstance(g, pcbnew.PCB_SHAPE)]
        if fab:
            bodies[ref] = (min(f[0] for f in fab), min(f[1] for f in fab),
                           max(f[2] for f in fab), max(f[3] for f in fab))
        else:
            bodies[ref] = (to_mm(poly.GetLeft()), to_mm(poly.GetTop()),
                           to_mm(poly.GetRight()), to_mm(poly.GetBottom()))
        for g in fp.GraphicalItems():
            if g.GetLayer() == FSILK:
                silk.append(box_of(g))

    for ref, (x, y, height) in layout.FIXED_REFS.items():
        text = board.FindFootprintByReference(ref).Reference()
        text.SetKeepUpright(False)
        style(text, height)
        text.SetTextAngleDegrees(0)
        text.SetPosition(vec(x, y))
        silk.append(tight(text))

    crowded = []
    small = lambda fp: (fp.GetCourtyard(pcbnew.F_CrtYd).Area())
    for fp in sorted(board.GetFootprints(), key=small):
        ref = fp.GetReference()
        text = fp.Reference()
        if not text.IsVisible() or ref in layout.FIXED_REFS:
            continue
        body = bodies[ref]
        own = [box_of(p) for p in fp.Pads()] + [body]
        x0, y0 = min(b[0] for b in own), min(b[1] for b in own)
        x1, y1 = max(b[2] for b in own), max(b[3] for b in own)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        best = None
        for height in (1.0, 0.8):
            style(text, height)
            text.SetKeepUpright(False)
            for rot in (0, 90):
                text.SetTextAngleDegrees(rot)
                text.SetPosition(vec(cx, cy))
                b = tight(text)
                hw, hh = (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
                spots = []
                for slide in (0, 0.2, -0.2, 0.4, -0.4, 0.8, -0.8, 1.2, -1.2, 1.8, -1.8, 2.4, -2.4):
                    for off in (0.1, 0.3, 0.6, 1.0, 1.5):
                        spots += [(cx + slide, y0 - hh - off, abs(slide) + off),
                                  (cx + slide, y1 + hh + off, abs(slide) + off),
                                  (x0 - hw - off, cy + slide, abs(slide) + off),
                                  (x1 + hw + off, cy + slide, abs(slide) + off)]
                for x, y, cost in spots:
                    t = (x - hw, y - hh, x + hw, y + hh)
                    if t[0] < 1.2 or t[1] < 1.2 or t[2] > W - 1.2 or t[3] > H - 1.2:
                        continue
                    if any(hits(t, p, 0.1) for p in pads):
                        continue
                    if any(hits(t, s, 0.08) for s in silk):
                        continue
                    if any(hits(t, bodies[o], 0.05) for o in bodies if o != ref):
                        continue
                    cost += 0.3 if rot else 0.0
                    if best is None or cost < best[0]:
                        best = (cost, x, y, rot, height)
            if best:
                break
        if best is None:
            crowded.append(ref)
            text.SetVisible(False)
            continue
        _c, x, y, rot, height = best
        style(text, height)
        text.SetTextAngleDegrees(rot)
        text.SetPosition(vec(x, y))
        b = tight(text)
        text.SetPosition(vec(x + (x - (b[0] + b[2]) / 2), y + (y - (b[1] + b[3]) / 2)))
        silk.append(tight(text))
    return crowded


def add_silkscreen(board):
    trim_edge_silk(board)
    taken = []
    for spec in layout.FRONT_LABELS:
        taken.append(tight(add_label(board, spec, FSILK)))
    for spec in layout.BACK_LABELS:
        add_label(board, spec, BSILK)
    for x, y, r, side in layout.MARKS:
        add_mark(board, x, y, r, side)
        if side == "F":
            taken.append((x - r - 0.2, y - r - 0.2, x + r + 0.2, y + r + 0.2))

    front = pad_boxes(board)
    for fp in board.GetFootprints():
        front += [box_of(g) for g in fp.GraphicalItems()
                  if g.GetLayer() in (FSILK, pcbnew.F_Fab) and isinstance(g, pcbnew.PCB_SHAPE)]
    add_border(board, FSILK, front)
    add_border(board, BSILK, pad_boxes(board, back=True))
    crowded = place_references(board, taken)
    if crowded:
        print("  no room to print: %s" % ", ".join(sorted(crowded)))


# ---------------------------------------------------------------------------

def build():
    board = pcbnew.BOARD()
    settings = board.GetDesignSettings()
    # The project file holds the rules DRC enforces; these keep a bare board
    # from rejecting the module's 0.2 mm thermal vias.
    settings.m_MinClearance = mm(0.15)
    settings.m_TrackMinWidth = mm(0.15)
    settings.m_MinThroughDrill = mm(0.2)
    settings.m_ViasMinSize = mm(0.5)
    settings.m_ViasMinAnnularWidth = mm(0.13)
    settings.m_HoleToHoleMin = mm(0.5)
    settings.m_CopperEdgeClearance = mm(0.5)
    settings.SetAuxOrigin(vec(0, H))

    block = board.GetTitleBlock()
    block.SetTitle(design.BOARD["name"])
    block.SetRevision(design.BOARD["revision"])
    block.SetDate(design.BOARD["date"])
    block.SetCompany("Zektopic")

    nets = add_footprints(board)
    assert_no_overlap(board)
    add_outline(board)
    add_copper(board, nets, copper(board))
    add_zones(board, nets)
    add_silkscreen(board)
    return board


if __name__ == "__main__":
    problems = design.check()
    if set(layout.PLACEMENT) != set(design.PARTS):
        problems.append("layout.py and design.py list different parts: %s"
                        % sorted(set(layout.PLACEMENT) ^ set(design.PARTS)))
    if problems:
        raise SystemExit("\n".join("design error: " + p for p in problems))

    board = build()
    pcbnew.SaveBoard(OUT, board)
    items = list(board.GetTracks())
    vias = sum(1 for t in items if isinstance(t, pcbnew.PCB_VIA))
    print("wrote %s" % OUT)
    print("  %g x %g mm, %d parts, %d nets, %d track segments, %d vias"
          % (W, H, len(design.PARTS), len(design.NETS), len(items) - vias, vias))
