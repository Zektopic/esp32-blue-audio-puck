"""
Checks the enclosure against the board and the bought-in parts.

    python check.py [board.step] [board.kicad_pcb]

The STEP is KiCad's export of the assembled board (File > Export > STEP). USB-C,
the headphone jack, the screen and the cell are not in it, so they are modelled
here from their drawings. Without a STEP only those parts are checked. With the
.kicad_pcb, the positions typed into enclosure.py are compared with the board's.

Exit code 0 means every check passed.
"""

import math
import os
import re
import sys
import warnings

import cadquery as cq
import numpy as np
import trimesh
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

import enclosure as E

FAILED = []


def report(ok, text):
    print(("  ok    " if ok else "  FAIL  ") + text)
    if not ok:
        FAILED.append(text)


def distance(a, b):
    d = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    return d.Value()


# ---------------------------------------------------------------------------
# What goes inside.
# ---------------------------------------------------------------------------
def bought_parts():
    px, py = E.OLED_PINS
    top = py - E.OLED_PIN_TO_TOP
    x0, x1 = px - E.OLED_W / 2, px + E.OLED_W / 2
    s = E.OLED_STANDOFF
    usb = E.box(0, 7.3, E.USB_Y - 4.47, E.USB_Y + 4.47, 0, 3.3)
    jack = E.box(36.1, 50, E.JACK_Y - 5.95, E.JACK_Y + 5.95, 0, 6.0)
    jack = jack.union(E.rod_x(E.JACK_Y, E.JACK_Z, 6.0, 49.9, 53.6))
    oled_pcb = E.box(x0, x1, top, top + E.OLED_H, s, s + E.OLED_PCB)
    glass = E.box(x0 + 0.3, x1 - 0.3, top + 4.02, top + 4.02 + 19.26, s + E.OLED_PCB, s + E.OLED_T)
    # Components on the module's back, 1.5 mm at most, inside its corner areas.
    back = E.box(x0 + 5, x1 - 5, top + 4.5, top + E.OLED_H - 4, s - 1.5, s)
    header = E.box(px - 5.08, px + 5.08, py - 1.25, py + 1.25, s - 2.5, s)
    for i in range(4):
        x = px - 3.81 + 2.54 * i
        header = header.union(E.box(x - .32, x + .32, py - .32, py + .32, -2.6, s + E.OLED_PCB + 2.0))
    cell = (cq.Workplane("XY").box(E.CELL_W, E.CELL_L, E.CELL_T)
            .edges("|Y").fillet(1.5).translate((0, 0, E.FLOOR + E.CELL_T / 2)))
    ant = E.box(25 - E.ANT_L / 2, 25 + E.ANT_L / 2, 41.8, 41.8 + E.ANT_W,
                E.Z_CEIL - E.Z0 + 0.2, E.Z_CEIL - E.Z0 + 0.4)
    # U.FL plug: 0.8 mm module board plus 2.5 mm, the tallest mated height.
    ufl = E.box(29.1, 32.1, 6.4, 9.4, 0.8, 3.3)
    jst = E.box(0.7, 6.5, 15.45, 17.6, 0.4, 4.6)
    board = E.slab(E.BOARD_W, E.BOARD_H, E.BOARD_R, E.Z_PCB, E.Z0)
    x0, x1, y0, y1 = E.NOTCH
    board = board.cut(E.box(x0 - 1, x1, y0, y1, -5, 1))
    for h in E.HOLES:
        board = board.cut(E.rod(*h, 2.2, 0, 30))
    return {"board": board, "USB-C socket": usb, "headphone jack": jack,
            "screen board": oled_pcb, "screen glass": glass, "screen back": back,
            "screen pins": header, "cell": cell, "antenna": ant,
            "antenna plug": ufl, "battery plug": jst}


def screws():
    out = {}
    for i, (x, y) in enumerate(E.HOLES):
        ax, ay = E.at(x, y)
        s = E.rod(x, y, 2.0, 1.7, 17.7)
        s = s.union(cq.Workplane("XY").workplane(offset=1.7).center(ax, ay).circle(1.9)
                    .workplane(offset=0.9).circle(1.0).loft())
        out["screw %d" % (i + 1)] = s
    return out


def board_components(path):
    """KiCad's STEP, split by reference and moved into case coordinates."""
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_LabelSequence
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    doc = TDocStd_Document(TCollection_ExtendedString("board"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    r.ReadFile(path)
    r.Transfer(doc)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    free = TDF_LabelSequence()
    tool.GetFreeShapes(free)
    found = {}
    for i in range(1, free.Length() + 1):
        kids = TDF_LabelSequence()
        tool.GetComponents_s(free.Value(i), kids, False)
        for j in range(1, kids.Length() + 1):
            lab = kids.Value(j)
            n = TDataStd_Name()
            name = n.Get().ToExtString() if lab.FindAttribute(TDataStd_Name.GetID_s(), n) else "?"
            shape = cq.Shape.cast(tool.GetShape_s(lab))
            found[name] = shape.moved(cq.Location(cq.Vector(-E.BOARD_W / 2, E.BOARD_H / 2, E.Z_PCB)))
    # J3's own pin strip is not fitted: the screen's pins go in its holes.
    return {k: v for k, v in found.items() if k != "J3" and not k.startswith("=>")}


def check_board_file(path):
    """Do the numbers in enclosure.py still match the KiCad board?"""
    print("Numbers against %s" % os.path.basename(path))
    text = open(path, encoding="utf-8").read()
    where, holes = {}, []
    for block in re.split(r"\n\t\(footprint ", text)[1:]:
        block = block.split("\n\t)")[0]
        pos = re.search(r"\n\t\t\(at ([-\d.]+) ([-\d.]+)", block)
        ref = re.search(r'"Reference" "([^"]*)"', block)
        xy = (float(pos.group(1)), float(pos.group(2)))
        if "MountingHole" in block[:120]:
            holes.append(xy)
        elif ref:
            where[ref.group(1)] = xy
    edges = [tuple(map(float, m)) for shape in
             re.findall(r"\n\t\(gr_(?:line|arc|rect)(.*?)\n\t\)", text, re.S) if "Edge.Cuts" in shape
             for m in re.findall(r"\((?:start|end|mid) ([-\d.]+) ([-\d.]+)\)", shape)]
    xs, ys = [e[0] for e in edges], [e[1] for e in edges]
    ox, oy = min(xs), min(ys)

    def same(what, got, want):
        report(all(abs(g - w) < 0.06 for g, w in zip(got, want)),
               "%s at %s" % (what, ", ".join("%.2f" % g for g in got))
               + ("" if all(abs(g - w) < 0.06 for g, w in zip(got, want)) else
                  "; enclosure.py has " + ", ".join("%.2f" % w for w in want)))

    def rel(ref):
        x, y = where[ref]
        return x - ox, y - oy

    same("outline", (max(xs) - ox, max(ys) - oy), (E.BOARD_W, E.BOARD_H))
    thick = re.search(r"\(thickness ([\d.]+)\)", text)
    same("thickness", (float(thick.group(1)),), (E.BOARD_T,))
    for got, want in zip(sorted((x - ox, y - oy) for x, y in holes), sorted(E.HOLES)):
        same("mounting hole", got, want)
    report(len(holes) == 4, "%d mounting holes" % len(holes))
    for ref, name in (("SW3", "prev"), ("SW2", "play"), ("SW1", "next")):
        same(ref, (rel(ref)[0], E.BOARD_H - rel(ref)[1] + E.SW_TIP), (E.BUTTONS[name][0], 2.75))
    for ref, name in (("SW4", "RST"), ("SW5", "BOOT")):
        same(ref, (rel(ref)[0], rel(ref)[1] + E.SW_TIP), (E.PINHOLES[name], 2.75))
    same("J1", (rel("J1")[1],), (E.USB_Y,))
    same("J2", (rel("J2")[1],), (E.JACK_Y,))
    same("D1", rel("D1"), E.LED)
    same("J3 pin 1", rel("J3"), (E.OLED_PINS[0] - 3.81, E.OLED_PINS[1]))


# ---------------------------------------------------------------------------
def check_solids(parts):
    print("Closed solids (STL files)")
    here = os.path.dirname(os.path.abspath(__file__))
    for name in parts:
        m = trimesh.load(os.path.join(here, "stl", name + ".stl"))
        report(m.is_watertight and m.is_winding_consistent and m.body_count == 1
               and parts[name].val().isValid(),
               "%s: watertight, one body, %.2f cm3" % (name, m.volume / 1000))


def check_overlap(parts):
    print("Case parts against each other")
    names = list(parts)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = sum(s.Volume() for s in parts[a].intersect(parts[b]).solids().vals())
            if v > 1e-3:
                report(False, "%s and %s overlap by %.3f mm3" % (a, b, v))
    report(True, "pairs compared: %d" % (len(names) * (len(names) - 1) // 2))


# Pairs that are meant to touch, with the smallest gap allowed.
TOUCH = {("divider", "board"), ("lid", "board"), ("screen-prop", "board"),
         ("screen-prop", "screen board"), ("screen-pin-spacer", "board"),
         ("screen-pin-spacer", "screen pins"), ("lid", "antenna"), ("body", "cell")}
TOUCH |= {("body", "screw %d" % n) for n in (1, 2, 3, 4)}


def check_fit(parts, inside):
    print("Case against the board and the bought-in parts (smallest gaps)")
    rows = []
    for a, p in parts.items():
        pb = p.val().BoundingBox()
        for b, q in inside.items():
            shape = q if isinstance(q, cq.Shape) else q.val()
            qb = shape.BoundingBox()
            apart = max(pb.xmin - qb.xmax, qb.xmin - pb.xmax, pb.ymin - qb.ymax,
                        qb.ymin - pb.ymax, pb.zmin - qb.zmax, qb.zmin - pb.zmax)
            if apart > 1.0:
                continue
            g = distance(p.val(), shape)
            if g < 1e-4 and (a, b) in TOUCH:
                v = sum(s.Volume() for s in p.intersect(cq.Workplane(obj=shape)).solids().vals())
                report(v < 1e-3, "%s rests on %s, overlap %.4f mm3" % (a, b, v))
                continue
            rows.append((g, a, b))
    rows.sort()
    limit = 0.09
    for g, a, b in rows:
        if g < limit or g < 0.5:
            report(g >= limit, "%.2f mm  %s / %s" % (g, a, b))
    print("        everything else is at least 0.50 mm clear (%d pairs)" % len(rows))


def check_under_screen(inside):
    """The screen covers the ESP32 module and its antenna socket."""
    print("Under the screen")
    for name in ("antenna plug", "U1"):
        if name in inside:
            shape = inside[name]
            shape = shape if isinstance(shape, cq.Shape) else shape.val()
            top = shape.BoundingBox().zmax - E.Z0
            free = E.OLED_STANDOFF - 1.5 - top
            report(free >= 0.5, "%s is %.2f mm high; %.2f mm left below the screen's own parts, "
                   "%.2f mm elsewhere" % (name, top, free, E.OLED_STANDOFF - top))


def check_buttons(parts, inside):
    print("Buttons")
    body, lid, board = parts["body"], parts["lid"], inside["board"]
    for name, ref in (("prev", "SW3"), ("play", "SW2"), ("next", "SW1")):
        cap = parts["button-" + name]
        x, _ = E.BUTTONS[name]
        pressed = cap.translate((0, E.BTN_STROKE, 0))
        foot = distance(pressed.val(), board.val())
        report(foot < 0.01, "%s: foot meets the board edge after %.2f mm" % (name, E.BTN_STROKE))
        push = E.BTN_STROKE - E.BTN_PLAY
        report(E.SW_TRAVEL <= push <= E.SW_TRAVEL + 0.15,
               "%s: plunger pushed %.2f mm, switch needs %.2f" % (name, push, E.SW_TRAVEL))
        if ref in inside:
            gap = distance(cap.val(), inside[ref])
            report(0.02 <= gap <= 0.2, "%s: %.2f mm to the plunger of %s at rest" % (name, gap, ref))
        for k in range(6):
            c = cap.translate((0, E.BTN_STROKE * k / 5, 0))
            for other, o in (("body", body), ("lid", lid)):
                if distance(c.val(), o.val()) < 0.09 :
                    report(False, "%s rubs on the %s at %.1f mm" % (name, other, E.BTN_STROKE * k / 5))
        out = cap.translate((0, -1, 0))
        v = sum(s.Volume() for s in out.intersect(body).solids().vals())
        report(v > 1, "%s: flange stops it leaving the wall" % name)
    # Tilt: how far a cap can turn in its slot before the flange touches.
    tilt = math.degrees(math.atan2(2 * E.BTN_CLR, E.WALL))
    report(E.BTN_W * math.tan(math.radians(min(tilt, 6))) < 1.0,
           "slot leaves %.2f mm each side; stands %.1f mm out, %.1f mm when pressed"
           % (E.BTN_CLR, E.BTN_OUT + 0, E.BTN_OUT - E.BTN_STROKE))


def check_assembly(parts, inside):
    """Everything goes in from above: nothing may collide on the way down."""
    print("Putting it together (each step lowered from above)")
    board = {k: v for k, v in inside.items()
             if k not in ("cell", "antenna") and not k.startswith("screw")}
    edge = {}
    for k, v in board.items():
        shape = v if isinstance(v, cq.Shape) else v.val()
        b = shape.BoundingBox()
        if max(abs(b.xmin), b.xmax, abs(b.ymin), b.ymax) > 17 or b.zmax > E.Z0 + 4:
            edge[k] = shape

    def clash(moving, still):
        hits = []
        for lift in (0.5, 1, 2, 3.5, 5, 7, 9):
            for a, p in moving.items():
                up = p.moved(cq.Location(cq.Vector(0, 0, lift)))
                for b, q in still.items():
                    ab, bb = up.BoundingBox(), q.BoundingBox()
                    if (ab.xmin > bb.xmax or bb.xmin > ab.xmax or ab.ymin > bb.ymax or
                            bb.ymin > ab.ymax or ab.zmin > bb.zmax or bb.zmin > ab.zmax):
                        continue
                    if distance(up, q) < 1e-6:
                        hits.append("%s / %s at %.1f mm" % (a, b, lift))
        return hits

    val = {k: v.val() for k, v in parts.items()}
    caps = {k: v for k, v in val.items() if k.startswith("button")}
    for text, moving, still in [
            ("divider into body", {"divider": val["divider"]}, {"body": val["body"]}),
            ("board into body", edge, {"body": val["body"]}),
            ("buttons into their slots", caps, dict(edge, body=val["body"])),
            ("lid onto everything", {"lid": val["lid"], "light-pipe": val["light-pipe"]},
             dict(edge, body=val["body"], **caps))]:
        hits = clash(moving, still)
        report(not hits, text + (": " + "; ".join(hits[:4]) if hits else ": free all the way"))


def check_print(parts):
    print("Printing (part as laid on the bed)")
    here = os.path.dirname(os.path.abspath(__file__))
    rng = np.random.default_rng(1)
    for name in parts:
        m = trimesh.load(os.path.join(here, "stl", name + ".stl"))
        pts, idx = trimesh.sample.sample_surface(m, 20000, seed=1)
        n = m.face_normals[idx]
        loc, ray, _ = m.ray.intersects_location(pts - n * 1e-3, -n, multiple_hits=False)
        t = np.linalg.norm(loc - pts[ray], axis=1)
        low = m.triangles_center[:, 2] < 0.05
        steep = (m.face_normals[:, 2] < -0.72) & ~low
        area = m.area_faces[steep].sum()
        bed = m.area_faces[low & (m.face_normals[:, 2] < -0.9)].sum()
        report(np.percentile(t, 1) >= 0.45,
               "%-18s wall: 1%% of surface under %.2f mm, median %.2f; bed contact %.0f mm2; "
               "flat overhang %.0f mm2" % (name, np.percentile(t, 1), np.median(t), bed, area))


def main():
    warnings.filterwarnings("ignore")
    parts = E.build()
    inside = bought_parts()
    inside.update(screws())
    for path in sys.argv[1:]:
        if path.endswith(".kicad_pcb"):
            check_board_file(path)
        else:
            comps = board_components(path)
            print("board STEP: %d components" % len(comps))
            inside.update(comps)
    check_solids(parts)
    check_overlap(parts)
    check_fit(parts, inside)
    check_under_screen(inside)
    check_buttons(parts, inside)
    check_assembly(parts, inside)
    check_print(parts)
    print("\n%s" % ("ALL CHECKS PASSED" if not FAILED else "%d FAILED" % len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
