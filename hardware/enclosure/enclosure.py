"""
Printed enclosure for the BlueAudio Puck carrier board, rev A2.

One set of numbers drives everything: the board's own dimensions first, then
the bought-in parts, then the case. Change a value, run the file, and every
STL and STEP is rewritten.

    pip install cadquery
    python enclosure.py            # writes stl/ and step/
    python check.py                # fit, travel, wall and overhang checks

Coordinates in the tables below are the board's own (Pcbnew's): origin at the
top-left corner, x right, y DOWN, z up from the top copper face. `at()` turns
them into case coordinates, where the board centre is (0, 0), Y points up the
page and z = 0 is the underside of the case.
"""

import math
import os

import cadquery as cq

# ---------------------------------------------------------------------------
# The board. Must match hardware/blueaudio-puck.kicad_pcb.
# ---------------------------------------------------------------------------
BOARD_W = 50.0
BOARD_H = 50.0
BOARD_R = 4.0
BOARD_T = 1.6
HOLES = [(4, 4), (46, 4), (4, 46), (46, 46)]          # M2, 2.2 mm

SW_TIP = 0.75              # plunger tip past the board edge, at rest
SW_TRAVEL = 0.3            # EVQ-PU data sheet: 0.3 +0.1
SW_Z = 0.82                # plunger centre above the board (part is 1.65 high)
BUTTONS = {                # name: (x on the bottom edge, icon)
    "prev": (15.0, "prev"),      # SW3 / BT3
    "play": (25.0, "play"),      # SW2 / BT2
    "next": (35.0, "next"),      # SW1 / BT1
}
PINHOLES = {"RST": 13.0, "BOOT": 37.0}                # x on the top edge

USB_Y, USB_Z = 32.0, 1.65                             # J1, left edge
JACK_Y, JACK_Z = 35.0, 3.0                            # J2, right edge
LED = (4.4, 39.6)                                     # D1
LED_TOP = 1.1
NOTCH = (0.0, 4.0, 18.5, 24.0)                        # battery lead notch
OLED_PINS = (25.0, 2.75)                              # middle of J3
PROG = (47.0, 15.95)                                  # middle of J5

# ---------------------------------------------------------------------------
# Bought-in parts. MEASURE YOURS and correct these before printing.
# ---------------------------------------------------------------------------
CELL_W, CELL_L, CELL_T = 34.0, 45.0, 6.0   # biggest cell the bay takes
CELL_SWELL = 0.7                           # room for swelling and foam tape

OLED_W, OLED_H = 27.3, 27.3                # module outline
OLED_PIN_TO_TOP = 1.65                     # pin row to the module's top edge
OLED_PCB = 1.0                             # module board thickness
OLED_T = 2.37                              # module board plus glass
OLED_STANDOFF = 5.5                        # board top to module underside
OLED_AA_FROM_PINS = 10.24                  # pin row to the picture's centre
WIN_W, WIN_H = 24.8, 13.0                  # window: viewing area is 23.9 x 12.1

ANT_L, ANT_W = 35.0, 9.0                   # stick-on 2.4 GHz antenna

INSERT_D, INSERT_L = 3.2, 4.6              # hole for an M2 heat-set insert

# ---------------------------------------------------------------------------
# The case.
# ---------------------------------------------------------------------------
GAP = 1.5                  # board edge to inner wall, all round
WALL = 2.0
FLOOR = 2.0
CEIL = 1.8
DIVIDER_T = 1.2            # plate between the cell and the board's pins
PIN_ROOM = 2.4             # divider to the board's underside
SPLIT = 3.0                # body/lid joint above the board: the jack's centre
RIM_GAP = 0.15             # the screws clamp the board, not the rims
LIP_CLR = 0.2
POST_D = 6.0
OLED_AIR = 0.43            # glass to the inside of the lid

# Buttons
BTN_PLAY = 0.10            # cap to plunger, and flange to wall, at rest
BTN_STROKE = 0.50          # cap movement before its foot meets the board edge
BTN_CLR = 0.25             # cap to its slot, each side
BTN_W, BTN_OUT = 7.0, 1.0  # width, and how far it stands out of the wall
BTN_Z0, BTN_Z1 = -1.0, 2.75
BTN_FLANGE_W = 8.6
BTN_FLANGE_Z0 = -1.8
BTN_POCKET = 0.8           # depth of the flange pocket in the wall

# --- derived ---------------------------------------------------------------
Z_DIV = FLOOR + CELL_T + CELL_SWELL        # underside of the divider
Z_PCB = Z_DIV + DIVIDER_T + PIN_ROOM       # underside of the board
Z0 = Z_PCB + BOARD_T                       # top of the board
Z_SPLIT = Z0 + SPLIT
Z_CEIL = Z0 + OLED_STANDOFF + OLED_T + OLED_AIR
Z_TOP = Z_CEIL + CEIL
IN_W, IN_H = BOARD_W + 2 * GAP, BOARD_H + 2 * GAP
OUT_W, OUT_H = IN_W + 2 * WALL, IN_H + 2 * WALL
IN_R, OUT_R = BOARD_R + GAP, BOARD_R + GAP + WALL


def at(x, y):
    """Board coordinates to case coordinates."""
    return x - BOARD_W / 2, BOARD_H / 2 - y


def slab(w, h, r, z0, z1, taper=0):
    """Rounded rectangle, centred, from z0 to z1."""
    s = cq.Workplane("XY").workplane(offset=z0).sketch().rect(w, h)
    s = s.vertices().fillet(r).finalize()
    return s.extrude(z1 - z0, taper=taper) if taper else s.extrude(z1 - z0)


def box(x0, x1, y0, y1, z0, z1):
    """Box given in board x/y and height above the board."""
    ax, ay = at(x0, y1)
    return (cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False)
            .translate((ax, ay, Z0 + z0)))


def rod(x, y, d, z0, z1):
    """Vertical cylinder at board x/y, z in case coordinates."""
    ax, ay = at(x, y)
    return cq.Workplane("XY").workplane(offset=z0).center(ax, ay).circle(d / 2).extrude(z1 - z0)


def rod_x(y, z, d, x0, x1):
    """Cylinder along x at board y, height z above the board."""
    _, ay = at(0, y)
    return (cq.Workplane("YZ").workplane(offset=x0 - BOARD_W / 2)
            .center(ay, Z0 + z).circle(d / 2).extrude(x1 - x0))


def rod_y(x, z, d, y0, y1):
    """Cylinder along y at board x, height z above the board."""
    ax, _ = at(x, 0)
    return (cq.Workplane("XZ").workplane(offset=-(BOARD_H / 2 - y0))
            .center(ax, Z0 + z).circle(d / 2).extrude(y1 - y0))


def corner_fill(z0, z1, shrink=0.0):
    """Solid between each screw post and the corner of the cavity."""
    cavity = slab(IN_W - 2 * shrink, IN_H - 2 * shrink, IN_R - shrink, z0, z1)
    out = None
    for sx in (-1, 1):
        for sy in (-1, 1):
            hx, hy = (BOARD_W / 2 - 4), (BOARD_H / 2 - 4)
            b = (cq.Workplane("XY").box(20, 20, z1 - z0, centered=False)
                 .translate((0, 0, z0)))
            b = b.mirror("YZ") if sx < 0 else b
            b = b.mirror("XZ") if sy < 0 else b
            b = b.translate((sx * hx, sy * hy, 0))
            out = b if out is None else out.union(b)
    return out.intersect(cavity)


def usb_opening():
    """Big enough for the plug's plastic, so it can seat fully."""
    _, ay = at(0, USB_Y)
    return (cq.Workplane("YZ").workplane(offset=-OUT_W / 2 - 1)
            .center(ay, Z0 + USB_Z).sketch().rect(12.9, 7.1).vertices().fillet(3.4)
            .finalize().extrude(WALL + GAP + 0.95))


def jack_opening():
    return rod_x(JACK_Y, JACK_Z, 6.5, BOARD_W + 0.1, BOARD_W + GAP + WALL + 1)


# ---------------------------------------------------------------------------
# Parts, each in its assembled position.
# ---------------------------------------------------------------------------
def make_body():
    b = slab(OUT_W, OUT_H, OUT_R, 0, Z_SPLIT).faces("<Z").edges().chamfer(1.0)
    b = b.cut(slab(IN_W, IN_H, IN_R, FLOOR, Z_SPLIT + 1))

    # Screw posts, up to the divider, tied into the corners.
    b = b.union(corner_fill(FLOOR - 0.1, Z_DIV))
    for x, y in HOLES:
        b = b.union(rod(x, y, POST_D, FLOOR - 0.1, Z_DIV))

    # Cell bay: low walls with gaps for the leads at both ends and the left.
    iw, il, t = CELL_W + 1.0, CELL_L + 1.0, 1.2
    ring = (cq.Workplane("XY").workplane(offset=FLOOR - 0.1).rect(iw + 2 * t, il + 2 * t)
            .rect(iw, il).extrude(Z_DIV - FLOOR + 0.1))
    ring = ring.cut(cq.Workplane("XY").box(80, 14, 40))
    ring = ring.cut(cq.Workplane("XY").box(18, 80, 40))
    b = b.union(ring.edges("|Z").fillet(0.5))

    # Ribs that hold the board 0.3 mm off centre at most.
    for x0, x1, y0, y1 in [(-GAP - 0.1, -0.3, 11, 13), (-GAP - 0.1, -0.3, 41.5, 43),
                           (50.3, 50.1 + GAP, 11, 13), (50.3, 50.1 + GAP, 42, 43.5),
                           (19, 21, -GAP - 0.1, -0.3), (29, 31, -GAP - 0.1, -0.3),
                           (7.6, 9.2, 50.3, 50.1 + GAP), (40.8, 42.4, 50.3, 50.1 + GAP)]:
        b = b.union(box(x0, x1, y0, y1, FLOOR - Z0 - 0.1, 0))

    # RESET and BOOT: a paper-clip hole with a guide right up to the plunger.
    for x in PINHOLES.values():
        b = b.union(rod_y(x, SW_Z, 4.0, -GAP - 0.1, -SW_TIP - 0.3))
        b = b.cut(rod_y(x, SW_Z, 1.8, -GAP - WALL - 1, 0))
        cone = (cq.Workplane("XZ").workplane(offset=-(BOARD_H / 2 + GAP + WALL))
                .center(at(x, 0)[0], Z0 + SW_Z).circle(1.5).workplane(offset=0.6)
                .circle(0.9).loft())
        b = b.cut(cone)

    b = b.cut(usb_opening()).cut(jack_opening())

    # Button slots, open at the top so the caps drop in.
    for x, _ in BUTTONS.values():
        w = BTN_W / 2 + BTN_CLR
        b = b.cut(box(x - w, x + w, 50 + GAP - 0.1, 50 + GAP + WALL + 1,
                      BTN_Z0 - BTN_CLR, SPLIT + 1))
        w = BTN_FLANGE_W / 2 + BTN_CLR
        b = b.cut(box(x - w, x + w, 50 + GAP - 0.1, 50 + GAP + BTN_POCKET,
                      BTN_FLANGE_Z0 - BTN_CLR, SPLIT + 1))

    # Countersunk M2 screws from below. The 45 degree seat prints unsupported.
    for x, y in HOLES:
        ax, ay = at(x, y)
        b = b.cut(rod(x, y, 2.4, -1, Z0)).cut(rod(x, y, 4.4, -1, 1.4))
        b = b.cut(cq.Workplane("XY").workplane(offset=1.4).center(ax, ay).circle(2.2)
                  .workplane(offset=1.0).circle(1.2).loft())

    # Labels beside the pinholes.
    for name, x in PINHOLES.items():
        ax, _ = at(x, 0)
        txt = (cq.Workplane("XZ").text(name, 3.2, 0.4, kind="bold")
               .rotate((0, 0, 0), (0, 0, 1), 180)
               .translate((ax, OUT_H / 2 - 0.4, Z0 + SW_Z - 4.2)))
        b = b.cut(txt)
    return b


def make_divider():
    """Keeps the board's solder joints off the cell, and spaces the board."""
    d = slab(BOARD_W, BOARD_H, BOARD_R, Z_DIV, Z_DIV + DIVIDER_T)
    for x, y in HOLES:
        d = d.union(rod(x, y, POST_D, Z_DIV, Z_PCB)).cut(rod(x, y, 2.4, 0, Z_TOP))
    x0, x1, y0, y1 = NOTCH
    return d.cut(box(x0 - 1, x1 + 1.0, y0 - 1.5, y1 + 1.5, -20, 0))


def make_lid():
    lid = slab(OUT_W, OUT_H, OUT_R, Z_SPLIT + RIM_GAP, Z_TOP).faces(">Z").edges().chamfer(1.4)
    lid = lid.cut(slab(IN_W, IN_H, IN_R, Z_SPLIT - 1, Z_CEIL))

    # Lip that drops inside the body, carried on a 45 degree shoulder.
    lip_out, lip_in = LIP_CLR, LIP_CLR + 1.0
    lo, hi = Z_SPLIT - 1.8, Z_SPLIT + 1.2
    lip = slab(IN_W - 2 * lip_out, IN_H - 2 * lip_out, IN_R - lip_out, lo, Z_SPLIT + RIM_GAP + 0.3)
    lip = lip.union(slab(IN_W + 0.2, IN_H + 0.2, IN_R + 0.1, Z_SPLIT + RIM_GAP, hi + 1.3))
    lip = lip.cut(slab(IN_W - 2 * lip_in, IN_H - 2 * lip_in, IN_R - lip_in, lo - 1, hi))
    lip = lip.cut(slab(IN_W - 2 * lip_in, IN_H - 2 * lip_in, IN_R - lip_in, hi - 0.001,
                       hi + 1.6, taper=-45))
    below = (lo - Z0 - 1, SPLIT + RIM_GAP)
    lip = lip.cut(box(9.0, 41.0, 49, 53, *below))                       # buttons
    lip = lip.cut(box(48, 53, JACK_Y - 3.6, JACK_Y + 3.6, *below))      # jack
    lip = lip.cut(box(-3, 2, USB_Y - 7, USB_Y + 7, *below))             # USB-C
    for x in PINHOLES.values():
        lip = lip.cut(box(x - 4, x + 4, -3, 1, *below))
    lid = lid.union(lip)

    # Screw posts down to the board.
    lid = lid.union(corner_fill(Z_SPLIT + RIM_GAP, Z_CEIL + 0.1))
    for x, y in HOLES:
        lid = lid.union(rod(x, y, POST_D, Z0, Z_CEIL + 0.1))
        lid = lid.cut(rod(x, y, INSERT_D, Z0 - 1, Z0 + INSERT_L))
        lid = lid.cut(rod(x, y, 2.2, Z0, Z0 + INSERT_L + 1.4))

    # Screen: window with a sloped edge, corner stops, and pads that press on
    # the module's board and never on its glass.
    px, py = OLED_PINS
    wx, wy = at(px, py + OLED_AA_FROM_PINS)
    win = (cq.Workplane("XY").workplane(offset=Z_CEIL - 1).center(wx, wy)
           .rect(WIN_W, WIN_H).extrude(CEIL + 2))
    bevel = (cq.Workplane("XY").workplane(offset=Z_TOP - 1.2).center(wx, wy)
             .rect(WIN_W, WIN_H).workplane(offset=1.3)
             .rect(WIN_W + 2.6, WIN_H + 2.6).loft())
    lid = lid.cut(win).cut(bevel)

    mx0, mx1 = px - OLED_W / 2, px + OLED_W / 2
    my0 = py - OLED_PIN_TO_TOP
    my1 = my0 + OLED_H
    ceil = Z_CEIL - Z0 + 0.1
    slack, t, arm = 0.45, 1.2, 4.5
    zstop = OLED_STANDOFF + 0.3
    a, b_, c, d = mx0 - slack, mx1 + slack, my0 - slack, my1 + slack + 0.4
    for x0, x1, y0, y1 in [(a - t, a, c - t, c + arm), (a - t, a + arm, c - t, c),
                           (b_, b_ + t, c - t, c + arm), (b_ - arm, b_ + t, c - t, c),
                           (a - t, a, d - arm, d + t), (a - t, a + arm, d, d + t),
                           (b_, b_ + t, d - arm - 1, d - 1.0)]:
        lid = lid.union(box(x0, x1, y0, y1, zstop, ceil))
    zpad = OLED_STANDOFF + OLED_PCB + 0.25
    for x0, x1 in [(mx0 + 0.2, mx0 + 3.4), (mx1 - 3.4, mx1 - 0.2)]:
        for y0, y1 in [(my0 + 0.1, my0 + 3.2), (my1 - 3.1, my1 - 0.1)]:
            lid = lid.union(box(x0, x1, y0, y1, zpad, ceil))

    # Shallow reliefs in the ceiling: screen pins, programming header, antenna.
    c0 = Z_CEIL - Z0
    lid = lid.cut(box(px - 5.6, px + 5.6, py - 1.6, py + 1.6, c0 - 0.1, c0 + 0.9))
    gx, gy = PROG
    lid = lid.cut(box(gx - 1.9, gx + 1.9, gy - 8.3, gy + 8.3, c0 - 0.1, c0 + 0.6))
    lid = lid.cut(box(25 - ANT_L / 2 - 0.25, 25 + ANT_L / 2 + 0.25, 41.6, 41.6 + ANT_W + 0.4,
                      c0 - 0.1, c0 + 0.4))

    lid = lid.cut(rod(*LED, 3.2, Z0, Z_TOP + 1))
    return lid.cut(usb_opening()).cut(jack_opening())


ICONS = {
    "next": [[(-2.3, 1.1), (-2.3, -1.1), (-0.7, 0)], [(-0.3, 1.1), (-0.3, -1.1), (1.3, 0)],
             [(1.7, 1.1), (1.7, -1.1), (2.3, -1.1), (2.3, 1.1)]],
    "play": [[(-2.0, 1.1), (-2.0, -1.1), (-0.2, 0)],
             [(0.4, 1.1), (0.4, -1.1), (1.0, -1.1), (1.0, 1.1)],
             [(1.6, 1.1), (1.6, -1.1), (2.2, -1.1), (2.2, 1.1)]],
}
ICONS["prev"] = [[(-x, z) for x, z in p] for p in ICONS["next"]]


def make_cap(name):
    """
    A cap that slides in the wall.

    The flange sits in a pocket and is wider than the slot, so the cap cannot
    fall out. The middle pushes the plunger. The two feet below it meet the
    board's edge after BTN_STROKE, so a hard press lands on the board and not
    on the switch. The gap between them lets the cap drop past the plunger.
    """
    x, icon = BUTTONS[name]
    face = SW_TIP + BTN_PLAY                       # touches the plunger
    foot = BTN_STROKE                              # meets the board edge
    back = GAP + BTN_POCKET - BTN_PLAY             # flange, against the wall
    out = GAP + WALL + BTN_OUT
    e = 50.0
    fw, sw = BTN_FLANGE_W / 2, BTN_W / 2
    stem = box(x - sw, x + sw, e + back - 0.5, e + out, BTN_Z0, BTN_Z1)
    stem = stem.faces("<Y").edges().chamfer(0.5)
    cap = stem.union(box(x - fw, x + fw, e + face, e + back, BTN_FLANGE_Z0, BTN_Z1))
    for x0, x1 in ((x - fw, x - 1.9), (x + 1.9, x + fw)):
        cap = cap.union(box(x0, x1, e + foot, e + back, BTN_FLANGE_Z0, -0.25))
    ax, ay = at(x, e + out)
    zc = Z0 + (BTN_Z0 + BTN_Z1) / 2
    for poly in ICONS[icon]:
        cut = (cq.Workplane("XZ").polyline([(p[0] * 0.95, p[1]) for p in poly]).close()
               .extrude(-0.4).translate((ax, ay, zc)))
        cap = cap.cut(cut)
    return cap


def make_light_pipe():
    p = rod(*LED, 2.9, Z0 + LED_TOP + 0.5, Z_TOP)
    return p.union(rod(*LED, 4.8, Z_CEIL - 1.2, Z_CEIL - 0.05))


def make_oled_prop():
    """Carries the screen's free edge; stands on bare board either side of C4/C10."""
    px, py = OLED_PINS
    mx0, mx1 = px - OLED_W / 2, px + OLED_W / 2
    y1 = py - OLED_PIN_TO_TOP + OLED_H - 0.1
    y0 = y1 - 3.0
    p = box(mx0 + 0.3, mx0 + 4.3, y0, y1, 0, OLED_STANDOFF)
    p = p.union(box(mx1 - 4.3, mx1 - 0.3, y0, y1, 0, OLED_STANDOFF))
    return p.union(box(mx0 + 0.3, mx1 - 0.3, y0, y1, 1.9, 3.4))


def make_pin_spacer():
    """Goes on the screen's pins before soldering, and sets its height."""
    px, py = OLED_PINS
    s = box(px - 5.3, px + 5.3, py - 1.3, py + 1.3, 0, OLED_STANDOFF - 2.5)
    for i in range(4):
        s = s.cut(rod(px - 3.81 + 2.54 * i, py, 1.3, 0, Z_TOP))
    return s


PARTS = {
    "body": make_body,
    "lid": make_lid,
    "divider": make_divider,
    "button-prev": lambda: make_cap("prev"),
    "button-play": lambda: make_cap("play"),
    "button-next": lambda: make_cap("next"),
    "light-pipe": make_light_pipe,
    "screen-prop": make_oled_prop,
    "screen-pin-spacer": make_pin_spacer,
}

# How each part lies on the printer's bed: (rotation axis, degrees).
PRINT_TURN = {
    "lid": ((1, 0, 0), 180),             # top face down
    "button-prev": ((1, 0, 0), 180),     # flat top face down
    "button-play": ((1, 0, 0), 180),
    "button-next": ((1, 0, 0), 180),
    "light-pipe": ((1, 0, 0), 180),
    "screen-prop": ((1, 0, 0), 90),      # on its long side, no bridge
}
COLOURS = {"body": (0.28, 0.33, 0.42), "lid": (0.36, 0.62, 0.80),
           "divider": (0.80, 0.80, 0.76), "light-pipe": (0.85, 0.95, 0.75),
           "screen-prop": (0.80, 0.80, 0.76), "screen-pin-spacer": (0.80, 0.80, 0.76)}


def colour(name):
    return cq.Color(*COLOURS.get(name, (0.93, 0.55, 0.20)))


def for_printing(name, part):
    if name in PRINT_TURN:
        axis, deg = PRINT_TURN[name]
        part = part.rotate((0, 0, 0), axis, deg)
    bb = part.val().BoundingBox()
    return part.translate((-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -bb.zmin))


def build():
    return {name: make() for name, make in PARTS.items()}


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    for sub in ("stl", "step"):
        os.makedirs(os.path.join(here, sub), exist_ok=True)
    parts = build()
    assembly = cq.Assembly(name="blueaudio-puck-enclosure")
    for name, part in parts.items():
        flat = for_printing(name, part)
        cq.exporters.export(flat, os.path.join(here, "stl", name + ".stl"),
                            tolerance=0.02, angularTolerance=0.15)
        cq.exporters.export(flat, os.path.join(here, "step", name + ".step"))
        assembly.add(part, name=name, color=colour(name))
        bb = flat.val().BoundingBox()
        print("%-18s %6.2f x %6.2f x %6.2f mm  %6.2f cm3" % (
            name, bb.xlen, bb.ylen, bb.zlen, part.val().Volume() / 1000))
    assembly.export(os.path.join(here, "step", "assembly.step"))
    print("outside: %.1f x %.1f x %.1f mm" % (OUT_W, OUT_H, Z_TOP))


if __name__ == "__main__":
    main()
