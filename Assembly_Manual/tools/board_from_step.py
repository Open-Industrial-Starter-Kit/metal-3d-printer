#!/usr/bin/env python3
"""Read Control Board V2's connector positions out of its own STEP model.

    python3 tools/board_from_step.py <board.step> <board.glb> content/board_v2.json

The wiring sheets draw the board as the board actually is, not as a generic
rectangle, so the connectors have to come from somewhere real. Two sources are
needed because neither alone is enough:

  * the STEP file carries the reference designators (J1, K4, U17 ...) as
    PRODUCT names, and each component's own SHAPE_REPRESENTATION holds the
    AXIS2_PLACEMENT_3D that puts it on the board - that is the position;
  * cascadio's GLB of the same STEP carries the geometry but renames every
    occurrence to a number, so it cannot say which body is J1 - but once the
    STEP has given a position, the GLB says how big the thing there is.

So: designator and origin from the STEP, footprint from the GLB, matched by
containment. Run once; the result is committed, and tools/build_wiring.py
reads it.
"""

import json
import pathlib
import re
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import glb_cad  # noqa: E402

DESIGNATOR = re.compile(r"(?:J|K|P|F|SW)\d+[A-Z]?")


def step_placements(path):
    """Designator -> (x, y, z) in board millimetres."""
    text = pathlib.Path(path).read_text(errors="replace")
    body = text[text.index("DATA;"):]
    ent = {int(m.group(1)): (m.group(2), m.group(3)) for m in
           re.finditer(r"#(\d+)\s*=\s*([A-Z_0-9]+)\s*\((.*?)\);", body, re.S)}
    refs = lambda s: [int(x) for x in re.findall(r"#(\d+)", s)]          # noqa: E731
    strs = lambda s: re.findall(r"'([^']*)'", s)                          # noqa: E731

    product = {i: strs(a)[0] for i, (t, a) in ent.items()
               if t == "PRODUCT" and strs(a)}
    formation = {i: refs(a)[0] for i, (t, a) in ent.items()
                 if t == "PRODUCT_DEFINITION_FORMATION" and refs(a)}
    definition = {}
    for i, (t, a) in ent.items():
        if t == "PRODUCT_DEFINITION":
            r = refs(a)
            if r and r[0] in formation and formation[r[0]] in product:
                definition[i] = product[formation[r[0]]]
    shape = {i: refs(a)[0] for i, (t, a) in ent.items()
             if t == "PRODUCT_DEFINITION_SHAPE" and refs(a)}

    def origin(axis):
        t, a = ent.get(axis, ("", ""))
        if t != "AXIS2_PLACEMENT_3D":
            return None
        r = refs(a)
        if not r or ent.get(r[0], ("", ""))[0] != "CARTESIAN_POINT":
            return None
        nums = re.findall(r"-?\d+\.?\d*(?:[eE][-+]?\d+)?",
                          ent[r[0]][1].split("(", 1)[-1])
        return [float(x) for x in nums[:3]]

    out = {}
    for i, (t, a) in ent.items():
        if t != "SHAPE_DEFINITION_REPRESENTATION":
            continue
        r = refs(a)
        if len(r) < 2 or r[0] not in shape or shape[r[0]] not in definition:
            continue
        name = definition[shape[r[0]]]
        if not DESIGNATOR.fullmatch(name):
            continue
        t2, a2 = ent.get(r[1], ("", ""))
        if t2 != "SHAPE_REPRESENTATION":
            continue
        for ref in refs(a2):
            point = origin(ref)
            if point and any(point):
                out[name] = point
                break
    return out


def glb_bodies(path):
    """(bbox, triangles) per component instance, in board millimetres.

    A component is the first two levels of the occurrence path: deeper levels
    are the pins, the shell and the plastic of one connector.
    """
    cad = glb_cad.CadGlb(path)
    bodies = {}
    for node_path, world, index in cad.mesh_nodes():
        verts, faces = cad.triangles(index, world)
        if len(faces) == 0:
            continue
        key = " / ".join(node_path.split(" / ")[:2])
        lo, hi = verts.min(0) * 1000.0, verts.max(0) * 1000.0
        if key in bodies:
            old_lo, old_hi, n = bodies[key]
            bodies[key] = (np.minimum(old_lo, lo), np.maximum(old_hi, hi),
                           n + len(faces))
        else:
            bodies[key] = (lo, hi, len(faces))
    return bodies


def main(step_path, glb_path, out_path):
    places = step_placements(step_path)
    bodies = glb_bodies(glb_path)
    board = max(bodies.values(), key=lambda b: (b[1][0] - b[0][0]) * (b[1][1] - b[0][1]))
    parts = {}
    for name, (x, y, _z) in sorted(places.items()):
        around = [(lo, hi) for lo, hi, _ in bodies.values()
                  if lo[0] - 2 <= x <= hi[0] + 2 and lo[1] - 2 <= y <= hi[1] + 2
                  and (hi[0] - lo[0]) * (hi[1] - lo[1]) < 4000]
        entry = {"x": round(x, 2), "y": round(y, 2)}
        if around:
            lo, hi = min(around, key=lambda b: (b[1][0] - b[0][0]) * (b[1][1] - b[0][1]))
            entry.update(w=round(hi[0] - lo[0], 2), h=round(hi[1] - lo[1], 2),
                         cx=round((lo[0] + hi[0]) / 2, 2),
                         cy=round((lo[1] + hi[1]) / 2, 2))
        parts[name] = entry
    data = {
        "note": ("Control Board V2 connector positions, read out of "
                 "pcb/Step/Metal_3D_Printer_PCB.step by tools/board_from_step.py. "
                 "Designators and origins come from the STEP's PRODUCT names and "
                 "placements, footprints from the cascadio GLB of the same file. "
                 "Millimetres, in the board's own coordinates."),
        "board": {"x0": round(board[0][0], 2), "y0": round(board[0][1], 2),
                  "x1": round(board[1][0], 2), "y1": round(board[1][1], 2)},
        "parts": parts,
    }
    pathlib.Path(out_path).write_text(json.dumps(data, indent=1) + "\n")
    print(f"{len(parts)} designators, board "
          f"{data['board']['x1'] - data['board']['x0']:.1f} x "
          f"{data['board']['y1'] - data['board']['y0']:.1f} mm -> {out_path}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
