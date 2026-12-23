"""
Draws the pictures in preview/.

    python render.py path/to/blueaudio-puck-board.step
"""

import os
import sys

import cadquery as cq
import vtk

import check
import enclosure as E

HERE = os.path.dirname(os.path.abspath(__file__))
INSIDE = {"board": (0.07, 0.34, 0.24), "cell": (0.75, 0.77, 0.80), "USB-C socket": (0.72, 0.72, 0.74),
          "headphone jack": (0.12, 0.12, 0.13), "screen board": (0.10, 0.22, 0.45),
          "screen glass": (0.04, 0.05, 0.08), "screen pins": (0.85, 0.70, 0.30),
          "antenna": (0.80, 0.50, 0.15), "battery plug": (0.93, 0.93, 0.90),
          "U1": (0.70, 0.71, 0.73), "J4": (0.93, 0.93, 0.90)}
HIDE = {"screen back", "antenna plug", "J5"}
EXPLODE = {"body": 0, "cell": 16, "divider": 34, "board": 50, "caps": 50, "prop": 66,
           "screen": 78, "lid": 104, "pipe": 112}


def actor(shape, rgb, lift=0.0, opacity=1.0):
    shape = shape if isinstance(shape, cq.Shape) else shape.val()
    verts, tris = shape.tessellate(0.05, 0.2)
    pts, cells = vtk.vtkPoints(), vtk.vtkCellArray()
    for v in verts:
        pts.InsertNextPoint(v.x, v.y, v.z + lift)
    for t in tris:
        cells.InsertNextCell(3, t)
    poly = vtk.vtkPolyData()
    poly.SetPoints(pts)
    poly.SetPolys(cells)
    clean = vtk.vtkCleanPolyData()
    clean.SetInputData(poly)
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputConnection(clean.GetOutputPort())
    normals.SetFeatureAngle(25)
    m = vtk.vtkPolyDataMapper()
    m.SetInputConnection(normals.GetOutputPort())
    a = vtk.vtkActor()
    a.SetMapper(m)
    p = a.GetProperty()
    p.SetColor(*rgb)
    p.SetOpacity(opacity)
    p.SetAmbient(0.2)
    p.SetDiffuse(0.8)
    p.SetSpecular(0.12)
    return a


def shot(actors, name, eye, target, up=(0, 0, 1), scale=40, size=(1400, 1000)):
    ren = vtk.vtkRenderer()
    ren.SetBackground(0.96, 0.96, 0.95)
    for a in actors:
        ren.AddActor(a)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetSize(*size)
    win.SetMultiSamples(8)
    win.AddRenderer(ren)
    cam = ren.GetActiveCamera()
    cam.SetPosition(*[t + 300 * e for t, e in zip(target, eye)])
    cam.SetFocalPoint(*target)
    cam.SetViewUp(*up)
    cam.ParallelProjectionOn()
    cam.SetParallelScale(scale)
    ren.ResetCameraClippingRange()
    for pos, power in (((0, 0, 1), 0.5), ((-0.9, 0.9, 0.8), 0.35), ((1.0, 0.2, 0.7), 0.2)):
        light = vtk.vtkLight()
        light.SetLightTypeToCameraLight()
        light.SetPosition(*pos)
        light.SetIntensity(power)
        ren.AddLight(light)
    win.Render()
    grab = vtk.vtkWindowToImageFilter()
    grab.SetInput(win)
    grab.ReadFrontBufferOff()
    out = vtk.vtkPNGWriter()
    out.SetFileName(os.path.join(HERE, "preview", name + ".png"))
    out.SetInputConnection(grab.GetOutputPort())
    out.Write()
    print(name)


def main():
    os.makedirs(os.path.join(HERE, "preview"), exist_ok=True)
    parts = E.build()
    inside = check.bought_parts()
    if len(sys.argv) > 1:
        inside.update(check.board_components(sys.argv[1]))
    inside = {k: v for k, v in inside.items() if k not in HIDE}
    rgb = {n: E.COLOURS.get(n, (0.93, 0.55, 0.20)) for n in parts}

    def inner(name):
        return INSIDE.get(name, (0.16, 0.16, 0.17))

    def group(name):
        if name.startswith("screen"):
            return "prop" if name in ("screen-prop", "screen-pin-spacer") else "screen"
        if name.startswith("button"):
            return "caps"
        return {"light-pipe": "pipe", "antenna": "lid"}.get(name, name if name in EXPLODE else "board")

    closed = [actor(p, rgb[n]) for n, p in parts.items()]
    closed += [actor(inside[n], inner(n)) for n in ("USB-C socket", "headphone jack", "screen glass", "board")]
    mid = (0, 0, E.Z_TOP / 2)
    shot(closed, "closed-front", (0.55, -0.85, 0.75), mid)
    shot(closed, "closed-back", (-0.75, 0.80, 0.70), mid)
    shot(closed, "closed-below", (0.5, -0.8, -0.8), mid)

    lifted = [actor(p, rgb[n], EXPLODE[group(n)]) for n, p in parts.items()]
    lifted += [actor(p, inner(n), EXPLODE[group(n)]) for n, p in inside.items()]
    shot(lifted, "exploded", (0.62, -0.95, 0.42), (0, 0, 68), scale=82, size=(1200, 1500))

    open_ = [actor(p, rgb[n]) for n, p in parts.items() if n not in ("lid", "light-pipe")]
    open_ += [actor(p, inner(n)) for n, p in inside.items() if n != "antenna"]
    shot(open_, "lid-off", (0.45, -0.75, 1.0), mid)
    shot([actor(parts["lid"], rgb["lid"]), actor(inside["antenna"], inner("antenna"))],
         "lid-inside", (0.35, -0.7, -1.0), (0, 0, E.Z_TOP - 4))

    # Cut through the play button and the middle of the screen.
    keep = cq.Workplane("XY").box(100, 200, 100).translate((-50, 0, 0))
    cut = []
    for n, p in list(parts.items()) + list(inside.items()):
        c = (p if isinstance(p, cq.Workplane) else cq.Workplane(obj=p)).intersect(keep)
        if c.solids().size():
            cut.append(actor(cq.Compound.makeCompound(c.solids().vals()), rgb.get(n, inner(n))))
    shot(cut, "section", (1, 0, 0), mid, scale=20, size=(1700, 1000))


if __name__ == "__main__":
    main()
