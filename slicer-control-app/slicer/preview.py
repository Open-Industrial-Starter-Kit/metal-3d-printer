"""
slicer/preview.py
Turning a sliced program back into something to look at.

``ui/pages/live_preview.py`` already parses G-code, and this is deliberately
not that. Its parser reads a machine job in one coordinate system; a routed
galvo program has two, and mixing them is actively misleading -- the scan paths
live at field coordinates 77..173 mm and the parking and recoat moves at machine
-405..0, so drawn in one space the part is a speck beside the recoater's throw
and the mirrors' positions masquerade as gantry positions.

What an operator wants to see is the part: the scan paths, in bed coordinates,
stacked by layer. So this extracts those and leaves the stage moves out --
parking and recoating are real motion, but they are not the shape of the thing
being printed, and including them would frame the view around the machine
instead of around the part.

**It classifies with the router's own rules**, ``retarget.classify`` and the
laser gate, rather than a second set that could disagree. What the preview
draws is then what the router routed, including the awkward cases: a jump
between islands stays a jump, and the per-layer gantry park stays out of the
scan. The same function handles both routes, because for an unrouted gantry
program the classification is all there is.

Output is the shape ``Gcode3DCanvas.set_parsed`` already takes --
``(segments, bounds)``, each segment ``(x0, y0, z0, x1, y1, z1, is_rapid,
line_index)`` -- so the canvas is reused without changes.
"""

import re

from . import retarget

_WORD = re.compile(r"([A-Za-z])\s*(-?\d*\.?\d+)")

#: When a program carries no layer height, lay the layers out at this spacing
#: so they are distinguishable. Display only; it never reaches the machine.
NOMINAL_LAYER_MM = 0.05


def _words(line):
    return {m.group(1).upper(): float(m.group(2)) for m in _WORD.finditer(line)}


def scan_segments(gcode, field_mm=retarget.DEFAULT_FIELD_MM,
                  bed_mm=retarget.DEFAULT_BED_MM, layer_height=None,
                  max_segments=400000):
    """``(segments, bounds)`` for the scan paths, in bed coordinates.

    Handles both routes. A routed program is recognised by its ``M611``
    markers and its galvo coordinates are mapped back out of the field; an
    unrouted one is already in bed coordinates and is taken as it is.

    ``max_segments`` is a ceiling, because a tall part at 0.05 mm is millions
    of moves and the canvas draws every one of them as a line. Past the
    ceiling the parse stops and says so through the returned count, rather
    than freezing the interface for a view nobody can read anyway.
    """
    routed = retarget.GALVO_MARKER in gcode
    offset = (float(field_mm) - float(bed_mm)) / 2.0 if routed else 0.0
    step = float(layer_height) if layer_height else NOMINAL_LAYER_MM

    segs = []
    layer = 0
    laser_on = False
    in_galvo = not routed          # an unrouted program is all one block
    x = y = None
    truncated = False

    for index, raw in enumerate(gcode.splitlines()):
        line = raw.strip()
        if not line:
            continue

        if routed:
            if line == retarget.GALVO_MARKER:
                in_galvo, x, y = True, None, None
                continue
            if line == retarget.STAGE_MARKER:
                in_galvo = False
                continue
            if line.startswith(retarget.LAYER_BREAK):
                in_galvo = False
                layer += 1
                continue

        kind = retarget.classify(line, laser_on=laser_on)
        if kind == "laser":
            laser_on = line.upper().startswith(("M3", "M4"))
            continue

        if not routed:
            # The piston reset is the layer boundary in an unrouted program:
            # OLOS emits "G92 Z0" once per recoat, at the top of each one.
            if kind == "stage" and "G92" in line.upper() and "Z" in line.upper():
                layer += 1
                x = y = None
            if kind != "galvo":
                continue
        elif not in_galvo:
            continue

        if kind != "galvo":
            continue

        w = _words(line.split(";", 1)[0])
        if "X" not in w and "Y" not in w:
            continue
        nx = w.get("X", x)
        ny = w.get("Y", y)
        if nx is None or ny is None:
            x, y = nx, ny
            continue

        bx, by = nx - offset, ny - offset
        if x is not None and y is not None:
            if len(segs) >= max_segments:
                truncated = True
                break
            z = layer * step
            rapid = ("G0" in line.upper()) or (w.get("S", 1) <= 0)
            segs.append((x - offset, y - offset, z, bx, by, z, rapid, index))
        x, y = nx, ny

    if not segs:
        return [], (0, 0, 0, 0, 0, 0), {"layers": 0, "truncated": False}

    xs = [s[0] for s in segs] + [s[3] for s in segs]
    ys = [s[1] for s in segs] + [s[4] for s in segs]
    zs = [s[2] for s in segs] + [s[5] for s in segs]
    bounds = (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
    # Layers that actually carry geometry, not the marker count. A routed
    # program ends with an M600 closing its last scan -- the gantry parks after
    # it -- so counting breaks reports one layer more than was ever scanned.
    drawn = len({round(s[2] / step) if step else 0 for s in segs})
    stats = {"layers": drawn, "truncated": truncated,
             "segments": len(segs),
             "marks": sum(1 for s in segs if not s[6]),
             "jumps": sum(1 for s in segs if s[6])}
    return segs, bounds, stats
