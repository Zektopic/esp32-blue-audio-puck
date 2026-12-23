"""
A two-layer negotiated-congestion router, in plain Python.

The rev A router laid nets in order and never moved one again, so whatever was
routed last found its way blocked: 25 of 33 nets, eight left over. This one
follows the PathFinder idea instead. Nets may overlap at first; every overlap
costs more on each pass, and nets keep being ripped up and re-laid until none
overlap. It either ends with every net routed and legal or says it did not.

It knows nothing about KiCad. gen_pcb.py hands it plain geometry (millimetres)
and gets back track segments and vias:

    problem = {
        "size": (w, h), "radius": corner radius, "notch": (x0, y0, x1, y1),
        "pads":  [{"net", "x", "y", "hw", "hh", "r", "top", "bottom",
                   "drill"}],               # half width/height, corner radius
        "keepouts": [{"kind": "rect"|"circle", "layers": "FB"|"F"|"via", ...}],
        "nets": {name: {"width", "neck", "dive", "pins": [pad index, ...]}},
        "fanout": [pad index, ...],         # GND pads that each need a via
    }

A net's "dive" multiplies the price of its vias, so that where two nets must
cross, the one carrying current or audio stays on top and the other ducks.

Bottom copper is the ground plane, so running there is priced at several times
the top: the router dips below only to cross something, and comes back up.
"""

import heapq
import math

G = 0.1                      # grid, mm
# Copper to copper is 0.2. Distances are tested between grid points, and a
# diagonal step cuts the corner by up to 0.007, so ask for that much more.
CLR = 0.207
EDGE = 0.5                   # copper to board edge
HOLE_CLR = 0.3               # copper to an unplated hole
HOLE_HOLE = 0.5              # drill edge to drill edge
VIA_DIA, VIA_DRILL = 0.6, 0.3
EPS = 1e-6

BOTTOM_COST = 2.6            # price of a millimetre on the ground plane
VIA_COST = 14.0              # in grid steps
NECK_COST = 2.2              # price of running a power net at its neck width


def rrect_dist(px, py, pad):
    """Distance from a point to a pad's copper edge, negative inside."""
    r = pad["r"]
    qx = abs(px - pad["x"]) - (pad["hw"] - r)
    qy = abs(py - pad["y"]) - (pad["hh"] - r)
    return (math.hypot(max(qx, 0.0), max(qy, 0.0))
            + min(max(qx, qy), 0.0) - r)


class Router:
    def __init__(self, problem, log=print):
        self.p = problem
        self.log = log
        self.W = int(round(problem["size"][0] / G)) + 1
        self.H = int(round(problem["size"][1] / G)) + 1
        self.N = self.W * self.H
        self.discs = {}
        self.base = {}           # half width -> cells barred by the edge etc.
        self.maps = {}           # (net, half width) -> barred cells
        self.hist = [0.0] * (2 * self.N)
        self.routes = {}         # key -> route
        self.vias = {}
        self._build_jobs()

    # --- geometry ----------------------------------------------------------

    def disc(self, radius):
        key = round(radius, 4)
        if key not in self.discs:
            n = int(radius / G) + 1
            self.discs[key] = [dx + dy * self.W
                               for dy in range(-n, n + 1) for dx in range(-n, n + 1)
                               if math.hypot(dx, dy) * G < radius - EPS]
        return self.discs[key]

    def _edge_dist(self, x, y):
        w, h = self.p["size"]
        r = self.p["radius"]
        qx, qy = abs(x - w / 2) - (w / 2 - r), abs(y - h / 2) - (h / 2 - r)
        d = -(math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r)
        if self.p.get("notch"):
            x0, y0, x1, y1 = self.p["notch"]
            dx = max(x0 - x, x - x1, 0)
            dy = max(y0 - y, y - y1, 0)
            d = min(d, math.hypot(dx, dy))
        return d

    def base_map(self, half, via=False):
        """Cells barred for copper of this half width whatever the net."""
        key = (half, via)
        if key in self.base:
            return self.base[key]
        W, H, N = self.W, self.H, self.N
        out = bytearray(2 * N)
        reach = int((EDGE + half + self.p["radius"]) / G) + 1
        notch = self.p.get("notch") or (0, 0, 0, 0)
        for y in range(H):
            inner = reach <= y < H - reach
            for x in range(W):
                if (inner and reach <= x < W - reach
                        and x * G > notch[2] + EDGE + half):
                    continue
                if self._edge_dist(x * G, y * G) < EDGE + half - EPS:
                    out[y * W + x] = out[N + y * W + x] = 1
        for k in self.p["keepouts"]:
            layers = k["layers"]
            if layers == "via" and not via:
                continue
            offs = {"F": (0,), "FB": (0, N), "via": (0, N)}[layers]
            grow = 0.0 if layers == "via" else half
            if k["kind"] == "circle":
                x0, x1 = k["x"] - k["r"] - grow, k["x"] + k["r"] + grow
                y0, y1 = k["y"] - k["r"] - grow, k["y"] + k["r"] + grow
            else:
                x0, y0, x1, y1 = k["box"]
                x0, y0, x1, y1 = x0 - grow, y0 - grow, x1 + grow, y1 + grow
            for iy in range(max(0, int(y0 / G)), min(H, int(y1 / G) + 2)):
                for ix in range(max(0, int(x0 / G)), min(W, int(x1 / G) + 2)):
                    px, py = ix * G, iy * G
                    if k["kind"] == "circle":
                        if math.hypot(px - k["x"], py - k["y"]) >= k["r"] + grow - EPS:
                            continue
                    elif not (x0 + EPS < px < x1 - EPS and y0 + EPS < py < y1 - EPS):
                        continue
                    for o in offs:
                        out[o + iy * W + ix] = 1
        self.base[key] = out
        return out

    def _stamp_pad(self, grid, pad, reach, offs):
        W, H = self.W, self.H
        x0 = max(0, int((pad["x"] - pad["hw"] - reach) / G))
        x1 = min(W - 1, int((pad["x"] + pad["hw"] + reach) / G) + 1)
        y0 = max(0, int((pad["y"] - pad["hh"] - reach) / G))
        y1 = min(H - 1, int((pad["y"] + pad["hh"] + reach) / G) + 1)
        for iy in range(y0, y1 + 1):
            for ix in range(x0, x1 + 1):
                if rrect_dist(ix * G, iy * G, pad) < reach - EPS:
                    for o in offs:
                        grid[o + iy * W + ix] = 1

    def static_map(self, net, half):
        """Cells where a track of this half width would touch foreign copper."""
        if (net, half) in self.maps:
            return self.maps[net, half]
        out = self.maps[net, half] = bytearray(self.base_map(half))
        N = self.N
        for pad in self.p["pads"]:
            if pad["net"] == net and net is not None:
                continue
            offs = ([0] if pad["top"] else []) + ([N] if pad["bottom"] else [])
            clr = HOLE_CLR if pad["npth"] else CLR
            self._stamp_pad(out, pad, half + clr, offs)
        return out

    def via_map(self, net):
        """Cells where a via of this net may not sit (one layer's worth)."""
        if (net, "via") in self.maps:
            return self.maps[net, "via"]
        both = self.base_map(VIA_DIA / 2, via=True)
        N = self.N
        out = self.maps[net, "via"] = bytearray(a | b for a, b in zip(both[:N], both[N:]))
        for pad in self.p["pads"]:
            clr = HOLE_CLR if pad["npth"] else CLR
            if pad["net"] == net and net is not None:
                # Same net: keep solder on the pad, not down the hole.
                clr = 0.1
            self._stamp_pad(out, pad, VIA_DIA / 2 + clr, [0])
            if pad["drill"]:
                hole = dict(pad, hw=pad["drill"][0] / 2, hh=pad["drill"][1] / 2)
                hole["r"] = min(hole["hw"], hole["hh"])
                self._stamp_pad(out, hole, VIA_DRILL / 2 + HOLE_HOLE, [0])
        return out

    # --- jobs --------------------------------------------------------------

    def _build_jobs(self):
        self.jobs = {}
        pads = self.p["pads"]
        for name, spec in self.p["nets"].items():
            self.jobs[name] = {"net": name, "pins": list(spec["pins"]),
                               "wide": spec["width"] / 2, "neck": spec["neck"] / 2,
                               "fanout": False,
                               "dive": VIA_COST * spec.get("dive", 1.0)}
        for i in self.p["fanout"]:
            self.jobs["GND#%d" % i] = {"net": pads[i]["net"], "pins": [i],
                                       "wide": self.p.get("gnd_width", 0.4) / 2,
                                       "neck": 0.1, "fanout": True, "dive": VIA_COST}
        for key, job in self.jobs.items():
            small = min(min(pads[i]["hw"], pads[i]["hh"]) for i in job["pins"])
            job["neck"] = min(job["neck"], max(0.1, math.floor(small * 20) / 20))
            job["wide"] = max(job["wide"], job["neck"])
            job["blkN"] = self.static_map(job["net"], job["neck"])
            job["blkW"] = (job["blkN"] if job["wide"] == job["neck"]
                           else self.static_map(job["net"], job["wide"]))
            job["via"] = self.via_map(job["net"])
            job["cells"] = {i: self._pad_cells(pads[i], job) for i in job["pins"]}

    def _pad_cells(self, pad, job):
        """Grid cells well inside a pad, nearest its centre first."""
        W, N = self.W, self.N
        found = []
        n = int(max(pad["hw"], pad["hh"]) / G) + 1
        cx, cy = int(round(pad["x"] / G)), int(round(pad["y"] / G))
        for iy in range(cy - n, cy + n + 1):
            for ix in range(cx - n, cx + n + 1):
                d = rrect_dist(ix * G, iy * G, pad)
                if d > -0.045:
                    continue
                c = iy * W + ix
                off = math.hypot(ix * G - pad["x"], iy * G - pad["y"])
                if pad["top"] and not job["blkN"][c]:
                    found.append((off, c))
                if pad["bottom"] and not job["blkN"][N + c]:
                    found.append((off, N + c))
        if not found:
            raise SystemExit("no way onto pad %s at %.2f, %.2f"
                             % (pad["net"], pad["x"], pad["y"]))
        found.sort()
        best = found[0][0]
        # Land near the centre: a track that only clips a pad's corner is weak.
        return [c for off, c in found if off <= best + 0.16]

    # --- occupancy ---------------------------------------------------------

    def _halo(self, route, half):
        """
        Cells where copper of this half width would hit the given route. Worked
        out once per route and width, since every other net asks.
        """
        halo = route["halo"].get(half)
        if halo is None:
            N = self.N
            halo = set()
            for h, cells in route["cells"].items():
                disc = self.disc(h + half + CLR)
                halo.update([c + d for c in cells for d in disc])
            disc = self.disc(VIA_DIA / 2 + half + CLR)
            for v in route["vias"]:
                for d in disc:
                    halo.add(v + d)
                    halo.add(v + d + N)
            route["halo"][half] = halo
        return halo

    def _via_halo(self, route, same_net):
        """As _halo(), for a via: either layer counts, and so does the hole."""
        name = "same" if same_net else "via"
        halo = route["halo"].get(name)
        if halo is None:
            N = self.N
            halo = set() if same_net else {c % N for c in self._halo(route, VIA_DIA / 2)}
            disc = self.disc(VIA_DRILL + HOLE_HOLE)
            halo.update([v + d for v in route["vias"] for d in disc])
            route["halo"][name] = halo
        return halo

    def occupancy(self, key, half):
        """How many other nets bar each cell for copper of this half width."""
        net = self.jobs[key]["net"]
        occ = {}
        for other, route in self.routes.items():
            if other != key and self.jobs[other]["net"] != net:
                for c in self._halo(route, half):
                    occ[c] = occ.get(c, 0) + 1
        return occ

    def via_occupancy(self, key):
        net = self.jobs[key]["net"]
        occ = {}
        for other, route in self.routes.items():
            if other != key:
                for c in self._via_halo(route, self.jobs[other]["net"] == net):
                    occ[c] = occ.get(c, 0) + 1
        return occ

    # --- search ------------------------------------------------------------

    def _search(self, job, sources, targets, occN, occW, occV, penalty, own_vias):
        """
        A* over both layers. sources: {cell: 0}. targets: set of cells, or None
        for a fanout, which may stop at any legal via.
        """
        W, N = self.W, self.N
        blkN, blkW, viab, hist = job["blkN"], job["blkW"], job["via"], self.hist
        root2 = math.sqrt(2.0)
        steps = ((1, 1.0), (-1, 1.0), (W, 1.0), (-W, 1.0),
                 (W + 1, root2), (W - 1, root2), (-W + 1, root2), (-W - 1, root2))
        if targets:
            xs = [(c % N) % W for c in targets]
            ys = [(c % N) // W for c in targets]
            tx0, tx1, ty0, ty1 = min(xs), max(xs), min(ys), max(ys)

            def heur(c):
                c %= N
                x, y = c % W, c // W
                dx = tx0 - x if x < tx0 else (x - tx1 if x > tx1 else 0)
                dy = ty0 - y if y < ty0 else (y - ty1 if y > ty1 else 0)
                return (dx + dy - 0.5858 * min(dx, dy)) * 1.001
        else:
            def heur(_c):
                return 0.0

        dist, came, heap, done = {}, {}, [], set()
        for c in sources:
            dist[c] = 0.0
            heapq.heappush(heap, (heur(c), c))
        while heap:
            _f, c = heapq.heappop(heap)
            if c in done:
                continue
            done.add(c)
            if targets is not None:
                if c in targets:
                    return self._trace(came, c)
            elif c >= N:
                return self._trace(came, c)
            g = dist[c]
            layer = 1.0 if c < N else BOTTOM_COST
            for d, length in steps:
                n = c + d
                if blkN[n] or n in done:
                    continue
                price = layer + hist[n]
                over = occW.get(n, 0)
                if blkW[n] or over:
                    price *= NECK_COST
                    over = occN.get(n, 0)
                ng = g + length * (price + over * penalty)
                if ng < dist.get(n, 1e18):
                    dist[n] = ng
                    came[n] = c
                    heapq.heappush(heap, (ng + heur(n), n))
            flat = c % N
            if not viab[flat]:
                n = c + N if c < N else c - N
                if n not in done and not blkN[n]:
                    crowd = occV.get(flat, 0)
                    # Holes of the same net still need their spacing.
                    if any(self._near(flat, v) for v in own_vias):
                        continue
                    ng = g + job["dive"] + (crowd * penalty * 6) + hist[flat] * 4
                    if ng < dist.get(n, 1e18):
                        dist[n] = ng
                        came[n] = c
                        heapq.heappush(heap, (ng + heur(n), n))
        return None

    def _near(self, a, b):
        W = self.W
        d = math.hypot(a % W - b % W, a // W - b // W) * G
        return 0 < d < VIA_DRILL + HOLE_HOLE - EPS

    @staticmethod
    def _trace(came, c):
        path = [c]
        while c in came:
            c = came[c]
            path.append(c)
        return path[::-1]

    def route_net(self, key, penalty):
        job = self.jobs[key]
        self.routes.pop(key, None)
        occN = self.occupancy(key, job["neck"])
        occW = occN if job["wide"] == job["neck"] else self.occupancy(key, job["wide"])
        occV = self.via_occupancy(key)
        N, W = self.N, self.W
        paths, vias = [], set()

        if job["fanout"]:
            path = self._search(job, dict.fromkeys(job["cells"][job["pins"][0]], 0),
                                None, occN, occW, occV, penalty, ())
            if path is None:
                raise SystemExit("no room for a ground via near %s" % key)
            paths = [path[:-1]]          # the last step is the via itself
            vias = {path[-1] % N}
        else:
            pads = self.p["pads"]
            left = list(job["pins"])
            first = left.pop(0)
            tree = set(job["cells"][first])
            joined = [first]
            while left:
                def gap(i):
                    return min(math.hypot(pads[i]["x"] - pads[j]["x"],
                                          pads[i]["y"] - pads[j]["y"]) for j in joined)
                nxt = min(left, key=gap)
                left.remove(nxt)
                path = self._search(job, dict.fromkeys(tree, 0),
                                    set(job["cells"][nxt]), occN, occW, occV,
                                    penalty, vias)
                if path is None:
                    raise SystemExit("%s cannot reach pad %d at all" % (key, nxt))
                for a, b in zip(path, path[1:]):
                    if abs(a - b) == N:
                        vias.add(a % N)
                paths.append(path)
                tree.update(path)
                tree.update(job["cells"][nxt])
                joined.append(nxt)
        self._store(key, paths, vias, occW)

    def _store(self, key, paths, vias, occW):
        """Give each step the wide width where it fits, else the neck."""
        job, N = self.jobs[key], self.N
        cells, segs = {}, []
        blkW = job["blkW"]
        for path in paths:
            for a, b in zip(path, path[1:]):
                if abs(a - b) == N:
                    continue
                fits = not (blkW[a] or blkW[b] or occW.get(a) or occW.get(b))
                half = job["wide"] if fits else job["neck"]
                segs.append((a, b, half))
                cells.setdefault(half, set()).update((a, b))
            if len(path) == 1:
                cells.setdefault(job["neck"], set()).add(path[0])
        self.routes[key] = {"cells": cells, "vias": vias, "segs": segs,
                            "paths": paths, "halo": {}}

    def conflicts(self, key):
        """Cells of this route that overlap another net's."""
        job, route = self.jobs[key], self.routes[key]
        net, bad = job["net"], set()
        for other, rival in self.routes.items():
            if other == key:
                continue
            same = self.jobs[other]["net"] == net
            if not same:
                for half, cells in route["cells"].items():
                    bad.update(cells & self._halo(rival, half))
            if route["vias"]:
                bad.update(route["vias"] & self._via_halo(rival, same))
        return bad

    def solve(self, passes=40):
        order = sorted(self.jobs, key=lambda k: (self.jobs[k]["fanout"],
                                                 -self.p["nets"].get(k, {}).get("priority", 0),
                                                 self._span(k)))
        penalty = 0.6
        todo = list(order)
        for n in range(passes):
            for key in todo:
                self.route_net(key, penalty)
            todo = []
            crowded = 0
            for key in order:
                bad = self.conflicts(key)
                if bad:
                    todo.append(key)
                    crowded += len(bad)
                    for c in bad:
                        self.hist[c] += 0.4
            self.log("  pass %2d: %d of %d nets still overlap (%d cells)%s"
                     % (n + 1, len(todo), len(order), crowded,
                        "  " + " ".join(todo) if 0 < len(todo) < 9 else ""))
            if not todo:
                break
            penalty = min(penalty * 1.5, 60.0)
        if todo:
            raise SystemExit("not routed: %s" % ", ".join(todo))
        self.straighten()
        for key in order:
            if self.conflicts(key):
                raise SystemExit("straightening broke %s" % key)

    def _span(self, key):
        pads = [self.p["pads"][i] for i in self.jobs[key]["pins"]]
        return (max(p["x"] for p in pads) - min(p["x"] for p in pads)
                + max(p["y"] for p in pads) - min(p["y"] for p in pads))

    # --- tidying -----------------------------------------------------------

    def _line(self, a, b, diagonal_first):
        """Cells of the two-leg 45-degree path from a to b."""
        W = self.W
        x, y, x1, y1 = a % W, a // W, b % W, b // W
        dx, dy = x1 - x, y1 - y
        sx, sy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
        diag, rest = min(abs(dx), abs(dy)), abs(abs(dx) - abs(dy))
        d = sy * W + sx
        s = sx if abs(dx) > abs(dy) else sy * W
        legs = [(d, diag), (s, rest)]
        if not diagonal_first:
            legs.reverse()
        out = [a]
        for step, count in legs:
            for _ in range(count):
                out.append(out[-1] + step)
        return out

    def straighten(self):
        """Replace staircases with the longest clean 45-degree runs that fit."""
        N = self.N
        for _ in range(2):
            for key, job in self.jobs.items():
                route = self.routes[key]
                occN = self.occupancy(key, job["neck"])
                occW = (occN if job["wide"] == job["neck"]
                        else self.occupancy(key, job["wide"]))
                blkN, blkW = job["blkN"], job["blkW"]
                # Points where another branch or a via joins must stay put.
                ends = set(v for v in route["vias"]) | set(v + N for v in route["vias"])
                seen = {}
                for path in route["paths"]:
                    for c in (path[0], path[-1]):
                        ends.add(c)
                    for c in set(path):
                        seen[c] = seen.get(c, 0) + 1
                ends.update(c for c, n in seen.items() if n > 1)

                def wide_ok(c):
                    return not (blkW[c] or occW.get(c))

                new_paths = []
                for path in route["paths"]:
                    out = [path[0]]
                    start = 0
                    stops = [i for i, c in enumerate(path) if c in ends and i]
                    for stop in stops:
                        run = path[start:stop + 1]
                        start = stop
                        if len(run) == 2 and abs(run[0] - run[1]) == N:
                            out.append(run[1])
                            continue
                        i = 0
                        while i < len(run) - 1:
                            j = len(run) - 1
                            piece = None
                            while j > i + 1:
                                want = all(wide_ok(c) for c in run[i:j + 1])
                                lay = N if run[i] >= N else 0
                                for first in (True, False):
                                    cand = [lay + c for c in
                                            self._line(run[i] - lay, run[j] - lay, first)]
                                    if all(not blkN[c] and not occN.get(c)
                                           and (not want or wide_ok(c)) for c in cand):
                                        piece = cand
                                        break
                                if piece:
                                    break
                                j -= 1 if j - i < 12 else max(1, (j - i) // 12)
                            if piece is None:
                                j = i + 1
                                piece = [run[i], run[j]]
                            out.extend(piece[1:])
                            i = j
                    new_paths.append(out)
                self._store(key, new_paths, route["vias"], occW)

    # --- output ------------------------------------------------------------

    def result(self):
        """Merged segments and vias, in millimetres."""
        W, N = self.W, self.N
        tracks, vias = [], []
        for key in self.jobs:
            net, route = self.jobs[key]["net"], self.routes[key]
            merged, last = [], None
            for a, b, half in route["segs"]:
                if last and last[1] == a and last[2] == half and last[3] == b - a:
                    last[1] = b
                else:
                    last = [a, b, half, b - a]
                    merged.append(last)
            for a, b, half, _d in merged:
                lay = "B" if a >= N else "F"
                a, b = a % N, b % N
                tracks.append([net, lay, round(2 * half, 3),
                               round(a % W * G, 3), round(a // W * G, 3),
                               round(b % W * G, 3), round(b // W * G, 3)])
            for v in sorted(route["vias"]):
                vias.append([net, round(v % W * G, 3), round(v // W * G, 3)])
        return {"tracks": tracks, "vias": vias}

    def stitch(self, net, spots, spacing):
        """Extra ground vias at legal spots, no two closer than spacing."""
        W = self.W
        self.jobs["stitch"] = {"net": net}
        self.routes["stitch"] = {"cells": {}, "vias": set(),
                                 "segs": [], "paths": [], "halo": {}}
        occ = self.via_occupancy("stitch")
        bar = self.via_map(net)
        placed = [v for r in self.routes.values() for v in r["vias"]
                  ] if spacing else []
        gnd = [v for k, r in self.routes.items() if self.jobs[k]["net"] == net
               for v in r["vias"]]
        added = []
        for x, y, near in spots:
            c = int(round(y / G)) * W + int(round(x / G))
            if bar[c] or occ.get(c):
                continue
            gap = near or spacing
            if any(math.hypot(c % W - v % W, c // W - v // W) * G < gap
                   for v in gnd + added):
                continue
            added.append(c)
        self.routes["stitch"]["vias"] = set(added)
        return [[net, round(v % W * G, 3), round(v // W * G, 3)] for v in added]
