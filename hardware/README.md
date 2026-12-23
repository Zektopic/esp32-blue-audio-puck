# BlueAudio Puck carrier board, rev A2

KiCad 10 schematic and PCB for a single-board version of the puck: ESP32-WROOM-32U,
PCM5102A DAC, Li-po charging, two separate 3V3 rails, OLED header, three user
buttons and a 3.5 mm output on 50 × 50 mm, two layers, drawn to JLCPCB's rules.

![The board from above](preview/board-top.png)

| File | What it is |
| --- | --- |
| [`blueaudio-puck.kicad_pro`](blueaudio-puck.kicad_pro) | Project: open this |
| [`blueaudio-puck.kicad_sch`](blueaudio-puck.kicad_sch) | Schematic |
| [`blueaudio-puck.kicad_pcb`](blueaudio-puck.kicad_pcb) | Board |
| [`bom.csv`](bom.csv) | Bill of materials |
| [`preview/`](preview/) | Renders of both sides, copper and schematic |
| [`scripts/`](scripts/) | The generator, see below |

## Read this before you order anything

> [!WARNING]
> **Nothing here has been fabricated or tested.** Every net is routed and the
> checks below pass, but it has never been a physical object. Work through
> [Check by hand before ordering](#check-by-hand-before-ordering) first.

## Verification

Actually run with KiCad 10.0.9, with the output quoted rather than summarised:

```
$ kicad-cli sch erc --severity-all
Found 4 violations                    # all lib_symbol_mismatch, see below

$ kicad-cli pcb drc --severity-all --schematic-parity --refill-zones
Found 1 violations                    # lib_footprint_mismatch, see below
Found 0 unconnected items
Found 0 schematic parity issues
```

All five are warnings that a part's drawing differs from the library copy, and
none is electrical:

- **Four symbols** (`AP2112K-3.3`, `LP2985-3.3`, two `MMBT3904`) are KiCad
  *derived* symbols, which the generator flattens to embed them. Eeschema's
  *Update Symbols from Library* clears it.
- **J1's footprint** has its silkscreen shortened where the library outline runs
  past the board edge. Its pads are untouched.

## What changed from rev A

Rev A was 60 × 64 mm with eight nets unrouted. This is a new layout, and the
datasheet review its README asked for found faults that routing alone would not
have fixed.

### Circuit

| Fault in rev A | Fix |
| --- | --- |
| Both regulators had their enable pin tied to **their own output**, so neither could ever switch on and the board would have been dead | U4.3 and U5.3 now go to VBAT, as both datasheets say to do when shutdown is unused. `design.py` checks it |
| The auto-reset transistors had no base resistors, so DTR and RTS drove into each other through a bare junction | R10 and R11, 10 kΩ, as on Espressif's DevKitC |
| Charger input capacitor C11 was 1 µF | 4.7 µF, the MCP73831 datasheet minimum |
| DAC charge pump capacitors C8 and C9 were 1 µF | 2.2 µF, the value in TI's application circuit |

GPIO assignments are unchanged, so the firmware needs no edit.

### Layout

- **The parts that meet the case now face out of it.** In rev A the headphone
  jack and the battery connector opened towards the middle of the board, the
  user buttons (side-push parts) had their plungers facing the headers, and only
  one of the four mounting holes was on the board.
- **Placed by function.** Battery and USB-C on the left with the charger behind
  them, the DAC beside the jack with its digital pins facing the module and its
  analogue pins facing away, user buttons along the bottom, RESET and BOOT on the
  opposite edge where a case can hide them behind pinholes.
- **Every bypass capacitor sits against its pin**, with no via between a
  DAC supply pin and its capacitor.
- **The bottom layer is one ground plane.** Signals only dip into it for short
  hops to cross each other, and ground vias stitch it to the pour on top.
- **Rounded corners, a silkscreen border and labels** on everything you plug in,
  press or probe. There is a pin legend on the back.

## Mechanics

Origin is the top-left corner, x right, y down, millimetres.

| | |
| --- | --- |
| Outline | 50 × 50, corner radius 4, 1.6 thick |
| Mounting | four M2 holes (2.2) at 4 mm from each edge, 5 mm circle clear of copper and parts |
| Notch | left edge, y 18.5 to 24, 4 deep: the cell's leads come up through it from underneath |
| Bottom edge | BT3, BT2, BT1 centred at x = 15, 25, 35; plungers reach 0.8 past the edge |
| Top edge | RESET at x = 13, BOOT at x = 37, OLED header pins from x = 21.19 to 28.81 |
| Left edge | USB-C centred at y = 31.95, flush |
| Right edge | headphone barrel centred at y = 35, 3.5 past the edge |

A 27 mm OLED module on J3 covers the ESP32, whose can is 3.2 mm high: use a
socket or spacers so the module clears it. U1's antenna socket is under there too.

## Check by hand before ordering

1. **Print the board at 1:1 and lay the real parts on it**, above all the USB-C
   socket, headphone jack, switches and OLED module. Their footprints come from
   KiCad's library and have not been compared with parts in hand.
2. **Battery polarity.** J4 pin 1 (left, marked `+`) is positive. JST PH leads
   are sold wired both ways round, and there is no reverse-polarity protection.
3. **R5 against your cell.** 2 kΩ charges at about 500 mA, which is too fast for
   a cell under roughly 500 mAh, or 1000 mAh if its datasheet says 0.5C. Charge
   current in mA is 1000 ÷ R5 in kΩ. At 500 mA the charger dissipates about
   0.65 W and will throttle itself when warm.
4. **Use a protected cell.** The board has no over-discharge cut-off and no
   temperature sensing.
5. **Holes under U1.** The library footprint has 0.2 mm thermal vias, which some
   fabs charge extra for on two layers.
6. **Never power J5's 3V3 pin** from the programming adapter while a cell or USB
   is connected.

## Worth considering for rev B

Not done here, because each changes the circuit rather than the layout:

- **A headphone amplifier.** The PCM5102A is specified for loads of 1 kΩ and up.
  It will be quiet into 32 Ω headphones, and out of spec. A TPA6132A2 fits.
- **TI's output filter**, 470 Ω and 2.2 nF per channel, once an amplifier is in.
- **Power path.** The load hangs on the cell, so charging while playing keeps
  the charger from seeing a clean end of charge.
- **USB surge protection** on VBUS and the CC pins, and a fuse.
- **A buck-boost regulator** in place of U4, for the 20 to 25% more runtime
  [`docs/hardware.md`](../docs/hardware.md) works out.

## How it is generated

Schematic and board come from **one** netlist, so they cannot disagree.

```
scripts/design.py         parts, nets, no-connects, board size  <- circuit
scripts/layout.py         positions, track widths, labels       <- layout
scripts/kisym.py          pulls symbols out of the KiCad libraries
scripts/check_sheet.py    catches stubs from different nets touching
scripts/gen_schematic.py  emits the .kicad_sch
scripts/route.py          the router
scripts/gen_pcb.py        emits the .kicad_pcb (needs KiCad's Python)
scripts/routes.json       the finished copper, reused until something changes
```

To regenerate:

```bash
cd hardware/scripts
python design.py          # netlist self-check
python check_sheet.py     # no two nets touching
python gen_schematic.py
"C:/Users/manup/AppData/Local/Programs/KiCad/10.0/bin/python.exe" gen_pcb.py
```

`gen_pcb.py` needs KiCad's bundled interpreter, because `pcbnew` lives only
there. The scripts look for KiCad's libraries in the usual places on Windows,
Linux and macOS; set `KICAD_SHARE` if yours are elsewhere.

**The whole board is reproducible.** `gen_pcb.py` places the parts, lays the
copper, pours the ground and prints the silkscreen, with nothing finished by
hand. If the netlist, placement or widths change it routes again, which takes a
minute or two; otherwise it reuses `routes.json`.

The router is new. Rev A's laid nets in order and never moved one again, so the
last eight found their way blocked. This one lets nets overlap at first, makes
every overlap cost more on each pass, and keeps re-laying them until none do.

**The generators overwrite their outputs.** Once you edit the board in KiCad,
stop running them, or the edits are lost.

## The design

```
USB-C ──> MCP73831 ──> Li-po ──┬──> AP2112K ──> +3V3  ──> ESP32, OLED, DAC digital
                               └──> LP2985  ──> +3V3A ──> DAC analogue
```

**Two regulators from the cell, not one.** The DAC's analogue rail gets its own
low-noise LP2985 with a bypass capacitor. Sharing a rail with a Bluetooth radio
is what makes a DAC hiss.

**No MCLK.** The PCM5102A has `SCK` grounded and runs from its internal PLL,
matching the hand-built prototype and what the firmware expects.

**JP1 sits in series with I²S data on GPIO 2.** That pin is a boot strapping
pin, and a DAC loading it is why the prototype needs BOOT held to flash. Lift
the jumper and the board flashes normally.

**Battery sense** is R7/R8, a 2:1 divider into GPIO 35, matching
`PUCK_BATTERY_DIVIDER_RATIO_X100=200`.

**Three user buttons** on GPIO 32/33/27, matching the firmware: SW1 is BT1
(next / volume up), SW2 is BT2 (play-pause / pairing), SW3 is BT3 (previous /
volume down). All active low straight to ground; the ESP32's internal pull-ups
mean no external resistors. SW4 and SW5 are RESET and BOOT.

There is **no LED on GPIO 27** on this board. The Kconfig help for
`PUCK_LED_GPIO` suggests 27 for an external status LED, which would collide with
BT3 on a breadboard. Here the only LED is D1, the charge indicator.

### Where it departs from `docs/hardware.md`

**No buck-boost.** `docs/hardware.md` specifies a TPS63020. KiCad's standard
library has no symbol for it, and inventing one is precisely the silent error
this generator exists to avoid.

**No headphone amplifier.** See the rev B list above.

## Manufacturing rules

Written into the project file, so DRC enforces them:

| | JLC minimum | DRC floor | Used here |
| --- | --- | --- | --- |
| Track width | 0.127 mm | 0.15 mm | 0.20 mm and up; power 0.4 to 0.6 mm |
| Clearance | 0.127 mm | 0.20 mm | 0.20 mm |
| Via | 0.20 mm drill | 0.50 / 0.20 mm | 0.60 mm, 0.30 mm drill |
| Hole to hole | 0.50 mm | 0.50 mm | 0.50 mm |
| Copper to edge | 0.20 mm | 0.50 mm | 0.50 mm |
| Silkscreen line | 0.15 mm | 0.08 mm | 0.15 mm; text 0.8 to 2.2 mm high |

**Teardrops are configured but not generated.** Run *Edit → Teardrops → Add
Teardrops* in Pcbnew if you want them.
