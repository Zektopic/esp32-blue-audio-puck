# Printed enclosure

A two-part case for the 50 x 50 mm carrier board, rev A2: 57 x 57 x 24 mm
outside, three buttons that press, and room for a Li-po cell under the board.

![Closed](preview/closed-front.png)

| File | What it is |
| --- | --- |
| [`enclosure.py`](enclosure.py) | The model (CadQuery). Every size is a named number at the top |
| [`stl/`](stl/) | One file per part, already lying the way it should print |
| [`step/`](step/) | The same parts as STEP, plus `assembly.step` with all of them in place |
| [`freecad/puck-case.FCStd`](freecad/puck-case.FCStd) | FreeCAD project with every part in place round the board |
| [`check.py`](check.py) | Checks fit, button travel, walls and overhangs |
| [`render.py`](render.py) | Draws [`preview/`](preview/) |

> [!WARNING]
> **Not printed yet.** The fit has been checked on the computer only. Print the
> `body` and one button first and try them on the real board.

## Measure these before you print

These parts were not known, so the case uses a common size. If yours differs,
change the number at the top of `enclosure.py` and run it again.

| Part | The case assumes | Name in `enclosure.py` |
| --- | --- | --- |
| Li-po cell | up to 34 x 45 x 6 mm, protection board included | `CELL_W`, `CELL_L`, `CELL_T` |
| 0.96" OLED module | 27.3 x 27.3 mm, 2.37 mm thick, pins 1.65 mm from the top edge, picture centre 10.24 mm below the pins (Winstar WEA012864D-03 drawing) | `OLED_*` |
| Antenna | flexible stick-on 2.4 GHz strip, up to 35 x 9 mm | `ANT_L`, `ANT_W` |
| Your printer | 0.25 mm gap round the buttons | `BTN_CLR` |

The screen matters most, because these modules differ from seller to seller.
Check its pin order too: the board has GND, VCC, SCL, SDA, and some modules swap
the first two.

## Parts to print

PETG or PLA, 0.4 mm nozzle, 0.2 mm layers, three walls, 25% infill, **no
supports**. Print the STL files as they lie.

| Part | Count | Notes |
| --- | --- | --- |
| `body` | 1 | |
| `lid` | 1 | Outer face down. No metal-filled or carbon-fibre filament: the antenna is inside |
| `divider` | 1 | Keeps the solder joints off the cell. Don't leave it out |
| `button-prev`, `button-play`, `button-next` | 1 each | 0.12 mm layers, slowly |
| `light-pipe` | 1 | Clear filament, with a brim. Or an 8.5 mm length of 3 mm clear rod |
| `screen-prop` | 1 | Holds up the screen's free edge |
| `screen-pin-spacer` | 1 | Sets the screen's height while you solder it |

Also needed:

- 4 countersunk M2 x 16 mm screws
- 4 M2 heat-set inserts for a 3.2 mm hole, 4 mm long at most
- A 2.4 GHz antenna whose lead has a U.FL (IPEX MHF1) plug. MHF4 plugs look
  alike and don't fit
- Thin double-sided foam tape for the cell

## Putting it together

![Exploded](preview/exploded.png)

1. Press the four inserts into the lid's posts with a soldering iron, flush.
2. Trim the solder joints under the board to 2 mm or less.
3. Plug the antenna's lead into the ESP32 module now. The screen covers the
   socket later.
4. Slide `screen-pin-spacer` on the screen's pins. Stand `screen-prop` on the
   board under the screen's other end, and solder the screen into J3 like that.
   The case is made for the screen's own pins, with no pin strip or socket in
   J3 and nothing in J5.
5. Check that the cell's plug has + on pin 1 of J4. Sellers wire these both
   ways round. Tape the cell into the body, leads towards the USB-C side.
6. Lay `divider` in, posts up, and bring the leads up through its notch.
7. Lower the board in and plug the cell into J4.
8. Drop the three buttons into their slots, feet down: previous, play, next from
   left to right as you look at them.
9. Stick the antenna in the shallow recess inside the lid, push `light-pipe` in
   from the inside, and put the lid on.
10. Turn it over and put in the four screws. Stop when they are snug.

To open it again, undo the four screws.

## How the buttons work

Each cap slides straight in through the wall and pushes its side switch.

- **Travel:** 0.5 mm, which pushes the switch 0.4 mm. It needs 0.3 mm.
- **Stop:** two feet on the cap then meet the edge of the board.
- **Return:** the switch's own spring pushes the cap back out.
- **Staying in:** a flange inside the wall is wider than the slot.

RESET and BOOT have no caps. They are 1.8 mm holes in the back wall for a
straightened paper clip.

## FreeCAD

![The case in FreeCAD](preview/freecad.png)

The case and the board are separate, coloured parts in it. They are plain solids without a history of steps, so you can measure, cut and add to them, but not change a number and rebuild. For that, use the script. The USB-C socket, headphone jack, screen, cell and antenna are blocks drawn from their data sheets, because KiCad has no models of them.

Checked in FreeCAD 1.1.3, apart from the script's own checks: every part is one closed solid, no part of the case touches the board, the screw holes line up, and a full-size USB-C plug and a 10 mm headphone plug go in. FreeCAD and CadQuery use the same geometry engine, so this does not replace a test print. Nothing has been printed yet. The USB-C opening leaves only 0.03 mm round the largest plug the standard allows, so try yours on the printed body.

## Checks

```
pip install cadquery trimesh rtree
python enclosure.py
python check.py board.step ../blueaudio-puck.kicad_pcb
```

`board.step` is KiCad's own export of the assembled board. The USB-C socket and
the headphone jack have no model in KiCad's library, so `check.py` adds them:
the jack from its data sheet, USB-C from its footprint and a 3.3 mm height.

Results on the rev A2 board, as routed on `hw/compact-rounded-layout`:

| Check | Result |
| --- | --- |
| Closed solids | all 9 parts watertight, one body each |
| Case parts overlapping | none, 36 pairs |
| Case against board, screen, cell, connectors | none overlap; smallest running gap 0.10 mm, cap to switch |
| Everything else | 0.20 mm or more |
| Antenna plug under the screen | 0.7 mm left with the tallest U.FL plug (2.5 mm) and 1.5 mm of parts behind the screen |
| Button travel | 0.40 mm at the switch, which needs 0.30 mm |
| Going together | each step drops in from above without catching |
| Walls | outer 2.0 mm, thinnest 0.8 mm (round the screw heads) |
| Overhangs | only small ones, printed without supports |
