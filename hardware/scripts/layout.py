"""
Where every part goes on the 50 x 50 mm board, and the words printed on it.

Coordinates are millimetres from the top-left corner of the board, x to the
right and y down, exactly as Pcbnew shows them. Rotations are KiCad degrees.

Placement by function, not by packing:

  top edge      RESET, OLED header, BOOT -- service parts, away from the thumb
  top centre    ESP32 module, its supply and EN parts against its left pins
  left edge     battery, then USB-C, with the charger directly behind the USB
  centre        3V3 digital regulator, between the battery and the module
  right edge    programming header, then the headphone jack
  lower right   DAC, turned so its digital pins face the module and its
                analogue pins face away from it, next to the jack
  bottom edge   previous / play / next, side-pressed through the edge

USB-C, the headphone jack and all five switches face out of the board. The
battery connector faces along the left edge into a notch, so the cell can lie
flat underneath and its leads come up through the notch without needing room
between the board and the case. In rev A the headphone jack and the battery connector faced inwards
and the three user buttons had their plungers pointing at the headers.
"""

# ref: (x, y, rotation)
PLACEMENT = {
    # --- edges ------------------------------------------------------------
    "SW4": (13.0, 2.0, 0),          # RESET, plunger out of the top edge
    "J3": (21.19, 2.75, 90),        # OLED header, centred on x = 25
    "SW5": (37.0, 2.0, 0),          # BOOT
    "J4": (2.6, 9.2, 0),            # battery; plug slides in above the lead notch
    "J1": (3.65, 31.95, 270),        # USB-C, face flush with the left edge
    "J5": (47.0, 22.3, 180),        # programming header, GND at the bottom
    "J2": (48.2, 35.0, 180),        # headphone jack, barrel out of the right
    "SW3": (15.0, 48.0, 180),       # previous / volume down
    "SW2": (25.0, 48.0, 180),       # play / pause
    "SW1": (35.0, 48.0, 180),       # next / volume up

    # --- module and what hangs off its left side --------------------------
    "U1": (25.0, 14.55, 0),
    "C2": (12.8, 5.5, 180),
    "C1": (12.8, 7.55, 180),        # 100n level with the 3V3 pin
    "C3": (12.8, 9.6, 180),         # EN delay, level with the EN pin
    "R1": (12.8, 11.65, 0),
    "C18": (12.8, 13.7, 180),       # battery sense, level with IO35
    "R8": (12.8, 15.75, 180),
    "R7": (12.8, 17.8, 0),
    "R2": (37.4, 22.8, 180),        # IO0 pull-up, level with IO0

    # --- auto-reset, between the module and the programming header --------
    "Q1": (37.4, 7.6, 180),
    "R10": (41.15, 8.55, 180),
    "Q2": (37.4, 11.6, 180),
    "R11": (41.15, 12.55, 180),

    # --- digital 3V3 regulator --------------------------------------------
    "C13": (7.0, 21.2, 270),
    "U4": (10.4, 21.2, 0),
    "C14": (13.7, 21.2, 270),

    # --- USB and charger --------------------------------------------------
    "R3": (11.0, 30.9, 0),          # CC1
    "R4": (11.0, 33.1, 0),          # CC2
    "C11": (14.7, 30.2, 270),
    "U3": (17.9, 31.5, 180),
    "R5": (15.4, 34.7, 180),        # charge current
    "C12": (21.75, 30.3, 0),
    "R6": (8.8, 39.6, 180),
    "D1": (4.4, 39.6, 0),           # charge light

    # --- analogue 3V3 regulator -------------------------------------------
    "C15": (18.6, 40.4, 270),
    "U5": (21.8, 40.4, 0),
    "C17": (25.6, 42.5, 0),
    "C16": (25.6, 40.0, 0),

    # --- DAC ---------------------------------------------------------------
    "U2": (30.5, 32.6, 90),
    "JP1": (31.3, 26.7, 270),
    "C4": (26.0, 26.9, 90),
    "C10": (28.1, 26.9, 90),
    "R9": (24.2, 33.0, 270),
    "C7": (25.0, 36.2, 180),
    "C8": (28.45, 38.0, 0),
    "C9": (31.2, 38.4, 270),
    "C5": (33.2, 38.4, 270),
    "C6": (32.6, 41.4, 0),
}

# Cut into the left edge for the cell's leads: x0, y0, x1, y1, inner radius.
NOTCH = (0.0, 18.5, 4.0, 24.0, 1.0)

# Copper and parts stay this far from each mounting hole's centre.
HOLE_CLEAR_RADIUS = 2.5

# ---------------------------------------------------------------------------
# Copper
# ---------------------------------------------------------------------------

# net: (track width, neck width near fine pads), mm. Everything else is a
# signal at SIGNAL_WIDTH. Widths follow current: 500 mA of charge current needs
# 0.12 mm for a 10 C rise, so these are about voltage drop and heat, not limits.
WIDTHS = {
    "VBUS": (0.6, 0.3),
    "VBAT": (0.6, 0.3),
    "+3V3": (0.5, 0.25),
    "+3V3A": (0.4, 0.25),
    "AUDIO_L": (0.3, 0.2),
    "AUDIO_R": (0.3, 0.2),
    "DAC_CAPP": (0.3, 0.2),
    "DAC_CAPM": (0.3, 0.2),
    "DAC_VNEG": (0.3, 0.2),
    "DAC_LDOO": (0.3, 0.2),
}
SIGNAL_WIDTH = 0.25
SIGNAL_NECK = 0.2

# Routed first, so they get the direct path.
PRIORITY = {
    "DAC_CAPP": 9, "DAC_CAPM": 9, "DAC_VNEG": 9, "DAC_LDOO": 9,
    "AUDIO_L": 8, "AUDIO_R": 8, "+3V3A": 7, "VBUS": 6, "VBAT": 6, "+3V3": 5,
    "I2S_BCK": 4, "I2S_LRCK": 4, "I2S_DATA_MCU": 4, "I2S_DATA": 4,
}

# How reluctant each net is to change layer; 1 for the rest. See route.py.
DIVE = {"+3V3": 4.0, "VBAT": 2.5, "VBUS": 3.0, "+3V3A": 4.0,
        "AUDIO_L": 5.0, "AUDIO_R": 5.0,
        "DAC_CAPP": 5.0, "DAC_CAPM": 5.0, "DAC_VNEG": 5.0, "DAC_LDOO": 5.0}

# Straight strips from a DAC pin to its own capacitor, kept free of other nets
# so that no signal can push a bypass connection onto the other layer.
RESERVED = [
    ("+3V3A", (26.4, 35.95, 27.7, 36.3)),       # pin 1 to C7
    ("DAC_CAPP", (28.1, 36.0, 28.35, 37.2)),    # pin 2 to C8
    ("DAC_CAPM", (29.4, 36.0, 29.65, 37.2)),    # pin 4 to C8
    ("DAC_VNEG", (30.05, 36.0, 30.3, 37.0)),    # pin 5 to C9
    ("+3V3A", (32.0, 36.0, 32.25, 37.1)),       # pin 8 to C5
]

# No tracks on the top here.
TOP_KEEPOUTS = [
    (17.4, 5.6, 32.6, 22.9),        # under the ESP32 module
    (0.0, 27.6, 6.6, 36.4),         # under the USB-C shell
    (17.0, 0.0, 32.8, 1.7),         # keeps the ground pour whole round J3
]

# Extra ground vias packed close to parts that shed heat through their GND pin.
# (x0, y0, x1, y1), pitch
HEAT_VIAS = [
    ((17.0, 28.0, 23.5, 34.5), 1.2),        # charger
    ((8.0, 18.8, 12.6, 24.6), 1.2),         # digital regulator
    ((16.9, 1.1, 20.2, 4.5), 2.0),          # ground pin of the OLED header
]
STITCH_PITCH = 5.0

# ---------------------------------------------------------------------------
# Silkscreen
# ---------------------------------------------------------------------------

BORDER_INSET = 0.8
BORDER_WIDTH = 0.25

# text, x, y, height, rotation, justify ("l", "c", "r")
FRONT_LABELS = [
    ("RESET", 7.5, 2.1, 0.9, 0, "c"),
    ("BOOT", 42.6, 2.1, 0.9, 0, "c"),
    ("GND", 18.0, 3.2, 0.9, 0, "c"),
    ("OLED", 31.85, 1.75, 0.8, 0, "c"),
    ("SDA", 31.85, 3.2, 0.9, 0, "c"),
    ("+", 2.6, 7.0, 1.0, 0, "c"),
    ("-", 4.6, 7.0, 1.0, 0, "c"),
    ("LI-PO 3.7V", 7.75, 11.6, 1.0, 90, "c"),
    ("USB-C 5V", 5.2, 25.6, 1.0, 0, "c"),
    ("CHG", 4.4, 41.6, 1.0, 0, "c"),
    ("PROG", 47.0, 7.3, 1.0, 0, "c"),
    ("RTS", 45.4, 9.6, 1.0, 0, "r"),
    ("DTR", 45.4, 12.14, 1.0, 0, "r"),
    ("TX", 45.4, 14.68, 1.0, 0, "r"),
    ("RX", 45.4, 17.22, 1.0, 0, "r"),
    ("3V3", 45.4, 19.76, 1.0, 0, "r"),
    ("GND", 45.4, 22.3, 1.0, 0, "r"),
    ("AUDIO OUT", 41.8, 42.1, 1.0, 0, "c"),
    ("BT3 PREV", 15.0, 44.9, 1.0, 0, "c"),
    ("BT2 PLAY", 25.0, 44.9, 1.0, 0, "c"),
    ("BT1 NEXT", 35.0, 44.9, 1.0, 0, "c"),
    ("PUCK A2", 39.2, 20.6, 0.9, 0, "c"),
]

# The back carries no parts, so it has room for the name, a pin legend for the
# two headers and the things worth knowing with a soldering iron in hand.
BACK_LABELS = [
    ("BlueAudio Puck", 25.0, 33.6, 2.2, 0, "c"),
    ("rev A2   2026-12   Zektopic", 25.0, 36.6, 1.1, 0, "c"),
    ("Lift JP1 if flashing fails", 25.0, 39.8, 0.9, 0, "c"),
    ("R5 sets charge: 2k 500mA, 4k7 210mA, 10k 100mA", 25.0, 41.6, 0.9, 0, "c"),
    ("Protected 3.7V Li-po cell only", 25.0, 43.2, 1.0, 0, "c"),
    ("GND", 21.19, 5.4, 0.8, 0, "c"),
    ("VCC", 23.73, 5.4, 0.8, 0, "c"),
    ("SCL", 26.27, 5.4, 0.8, 0, "c"),
    ("SDA", 28.81, 5.4, 0.8, 0, "c"),
    ("OLED", 25.0, 6.9, 1.0, 0, "c"),
    ("RTS", 45.4, 9.6, 1.0, 0, "r"),
    ("DTR", 45.4, 12.14, 1.0, 0, "r"),
    ("TX", 45.4, 14.68, 1.0, 0, "r"),
    ("RX", 45.4, 17.22, 1.0, 0, "r"),
    ("3V3", 45.4, 19.76, 1.0, 0, "r"),
    ("GND", 45.4, 22.3, 1.0, 0, "r"),
    ("+", 2.6, 11.2, 1.2, 0, "c"),
    ("-", 4.6, 11.2, 1.2, 0, "c"),
    ("BATT", 3.8, 13.0, 1.0, 0, "c"),
]

# References with only one sensible spot: x, y, height. U1's is under the module.
FIXED_REFS = {
    "J3": (18.1, 1.75, 0.8),
    "U1": (25.0, 20.0, 1.5),
    "J2": (41.5, 35.0, 1.5),
}

# The puck mark: a ring with a level meter inside. (x, y, radius, layer)
MARKS = [
    (39.2, 16.6, 2.7, "F"),
    (25.0, 21.0, 8.5, "B"),
]
MARK_BARS = (0.25, 0.55, 0.9, 0.6, 1.0, 0.45, 0.7, 0.3)
