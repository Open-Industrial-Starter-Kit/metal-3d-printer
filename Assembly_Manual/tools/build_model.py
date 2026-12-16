#!/usr/bin/env python3
"""Turn the STEP export into the manual's two GLB files.

    python3 tools/build_model.py <machine.glb from cascadio>

writes public/OISK_Metal_3D_Printer_All_In.glb and ..._All_Out.glb.

The input is whatever cascadio makes of cad/Step/OISK Metal 3D Printer.step;
see README.md, 'The 3D model'. This script does the regrouping the manual needs:
the CAD is organised by sub-assembly, the manual by assembly step, and the two
do not line up. content/model_map.json says which CAD solid belongs to which
step and which of them carry a part name.

What comes out has exactly the shape App.jsx and Model.jsx expect:

    scene
      <step id>                 node with children and no mesh -> Object3D
        <part name>             mesh, two or more primitives   -> Group
        <step id>_structure     mesh                           -> Mesh or Group

three.js decides those three classes by the node's mesh and primitive count,
and Model.jsx tells steps from parts by exactly that test, so the primitive
splitting in glb_cad.GlbWriter is load-bearing, not an optimisation.
"""

import fnmatch
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fasteners  # noqa: E402
import glb_cad  # noqa: E402
from parts import split_qty  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
STEPS = json.loads((HERE / "content" / "assembly_steps.json").read_text())
MAP = json.loads((HERE / "content" / "model_map.json").read_text())
PUB = HERE / "public"
BASE = STEPS["model_basename"]


def dims_mm(verts):
    """Bounding box sides in millimetres, sorted small to large."""
    return np.sort((verts.max(0) - verts.min(0)) * 1000.0)


def matches(rule, path, size):
    if not fnmatch.fnmatch(path, rule["path"]):
        return False
    want = rule.get("dims")
    if want is None:
        return True
    return all(lo <= s <= hi for s, (lo, hi) in zip(size, want))


def classify(cad):
    """Assign every CAD solid to a step, and to a part name where one is known."""
    taken = {}               # (step, part) -> [ (verts, faces), ... ]
    context = {}             # step -> [ (verts, faces), ... ]
    used = [0] * len(MAP["rules"])
    dropped = unmatched = 0
    dropped_tris = 0
    report = []

    for path, world, index in cad.mesh_nodes():
        verts, faces = cad.triangles(index, world)
        if len(faces) == 0:
            continue
        for solid_verts, solid_faces in glb_cad.split_components(verts, faces):
            size = dims_mm(solid_verts)
            hit = None
            for i, rule in enumerate(MAP["rules"]):
                if rule.get("limit") and used[i] >= rule["limit"]:
                    continue
                if matches(rule, path, size):
                    hit, used[i] = rule, used[i] + 1
                    break
            if hit is not None and hit.get("drop"):
                dropped += 1
                dropped_tris += len(solid_faces)
                continue
            if hit is not None:
                step = hit["step"]
                part = hit.get("part")
            else:
                step = next((s for pat, s in MAP["fallback"].items()
                             if fnmatch.fnmatch(path, pat)), None)
                part = None
                if step is None:
                    unmatched += 1
                    report.append(f"  no rule and no fallback: {path}  {size.round(0)}")
                    continue
            if part:
                taken.setdefault((step, part), []).append((solid_verts, solid_faces))
            else:
                context.setdefault(step, []).append((solid_verts, solid_faces))

    strays = reject_strays(taken, context)
    print(f"dropped {dropped} solids ({dropped_tris} triangles), "
          f"{unmatched} with nowhere to go, {strays} parked outside the machine")
    for line in report[:20]:
        print(line)
    for i, rule in enumerate(MAP["rules"]):
        if used[i] == 0 and not rule.get("drop"):
            print(f"  rule matched nothing: {rule['path']} "
                  f"{rule.get('dims', '')} -> {rule.get('part') or rule.get('step')}")
    return taken, context


# ------------------------------------------------------------- fasteners
# The housing is bolted together with ISO 7380 button heads and the door is
# held shut with DIN 316 wing bolts, but the CAD has no fasteners and no holes
# to hang them on - neither the BREP faces nor a mesh scan of the Frame and
# Housing branch finds one in the M3..M12 range. So the pattern here is
# derived, not read: round the edge of each sheet, on the face that looks
# outwards, at the pitch the step's remarks state. It is indicative, and the
# remarks on steps 08.1 and 08.4 say so.
SCREW_INSET = 0.012          # m from the edge of the sheet
SCREW_PITCH = 0.22           # m, a maximum - see face_screws
HOUSING_HIDDEN = {(1, -1)}   # the underside: it sits on the foot rails


def add_fasteners(taken, context):
    """Put screws on the housing panels and wing bolts round the door."""
    shell = [p for p in context.get("081_Chamber_Panels", [])
             if (p[0].max(0) - p[0].min(0)).max() > 1.4]
    panels = taken.get(("081_Chamber_Panels", "Aluminium panel 3 mm"), [])
    inside = np.mean([(v.min(0) + v.max(0)) / 2.0 for v, _ in shell or panels], axis=0)

    heads, covered = [], []
    for verts, faces in panels:
        # A 3 mm sheet has two big faces; the one looking away from the
        # machine is the one you drive a screw into.
        out = max(fasteners.outer_faces(verts, faces, min_area=0.02),
                  key=lambda f: _outwardness(f, inside), default=None)
        if out is None:
            continue
        covered.append(out[:3])
        heads += fasteners.face_screws(verts, faces, *out,
                                       inset=SCREW_INSET, pitch=SCREW_PITCH)
    for verts, faces in shell:
        for face in fasteners.outer_faces(verts, faces, skip=HOUSING_HIDDEN):
            # The shell's own back and front flanges are under the aluminium
            # panels, and the panel in front of them already carries the row.
            if any(axis == face[0] and sign == face[1]
                   and abs(plane - face[2]) < 0.02 for axis, sign, plane in covered):
                continue
            heads += fasteners.face_screws(verts, faces, *face,
                                           inset=SCREW_INSET, pitch=SCREW_PITCH)

    screws = fasteners.studded(heads, fasteners.button_head, size="M6", length=12.0)
    if screws is not None:
        taken[("081_Chamber_Panels", "Screws ISO 7380 M6")] = [screws]
    bolts = door_bolts(taken)
    mesh = fasteners.studded(bolts, fasteners.wing_screw, size="M6", length=14.0)
    if mesh is not None:
        taken[("084_Fit_The_Door", "Butterfly bolts DIN 316 M6")] = [mesh]
    print(f"fasteners: {len(heads)} ISO 7380 M6 button heads on the housing, "
          f"{len(bolts)} DIN 316 M6 wing bolts round the door")
    check_count("081_Chamber_Panels", "Screws ISO 7380 M6", len(heads))
    check_count("084_Fit_The_Door", "Butterfly bolts DIN 316 M6", len(bolts))


def check_count(step, part, placed):
    """The parts list states a quantity; the model has to show that many."""
    for s in STEPS["steps"]:
        if s["id"] != step:
            continue
        for entry in s["parts"]:
            name, qty = split_qty(entry)
            if name == part and qty != placed:
                print(f"  {step}: the parts list says {qty} x '{part}', "
                      f"the model places {placed} - fix content/assembly_steps.json")


def _outwardness(face, inside):
    """How far this face points away from the middle of the housing."""
    axis, sign, plane, _ = face
    return sign * (plane - inside[axis])


def door_bolts(taken, inset=0.015, count_long=3, count_short=2):
    """Wing bolts round the door opening, on every side but the hinges'.

    Three across the top, three across the bottom and two down the handle
    side: eight, as step 08.4 says. The hinge side gets none - the door turns
    on it.
    """
    door = taken.get(("082_Prepare_The_Door", "Front door"), [])
    hinges = taken.get(("082_Prepare_The_Door", "Hinge ZD-50-50-A"), [])
    if not door:
        return []
    verts = np.vstack([v for v, _ in door])
    lo, hi = verts.min(0), verts.max(0)
    face = int(np.argmin(hi - lo))                 # the door's thickness
    u, w = [i for i in range(3) if i != face]      # width, height
    if hi[w] - lo[w] > hi[u] - lo[u]:
        u, w = w, u
    plane = hi[face]                               # the outside of the door
    # The hinge side is wherever the hinge leaves are; the bolts stay off it.
    if hinges:
        pivot = np.mean([(v.min(0) + v.max(0))[u] / 2.0 for v, _ in hinges])
    else:
        pivot = hi[u]
    far = lo[u] + inset if pivot > (lo[u] + hi[u]) / 2.0 else hi[u] - inset
    near = hi[u] - inset if far < (lo[u] + hi[u]) / 2.0 else lo[u] + inset

    def across(a, b, n):
        return [a + (b - a) * (2 * i + 1) / (2 * n) for i in range(n)]

    points = []
    for edge in (lo[w] + inset, hi[w] - inset):
        points += [(x, edge) for x in across(far, near, count_long)]
    points += [(far, y) for y in across(lo[w] + inset, hi[w] - inset, count_short)]

    out = []
    direction = np.zeros(3)
    direction[face] = 1.0
    for x, y in points:
        origin = np.empty(3)
        origin[u], origin[w], origin[face] = x, y, plane
        out.append((origin, direction))
    return out


def reject_strays(taken, context, reach=2.0):
    """Drop solids that sit metres away from the machine.

    The CAD has a few bodies parked off to the side - a spare diode head, a
    clip from the mains relay at x=17.9 m. Left in, they decide the scene's
    bounding box and push the machine out of the camera's near/far range.
    """
    pools = list(taken.values()) + list(context.values())
    centres = np.array([((v.min(0) + v.max(0)) / 2.0)
                        for pieces in pools for v, _ in pieces])
    middle = np.median(centres, axis=0)
    removed = 0
    for pieces in pools:
        for i in range(len(pieces) - 1, -1, -1):
            v, _ = pieces[i]
            if np.linalg.norm((v.min(0) + v.max(0)) / 2.0 - middle) > reach:
                pieces.pop(i)
                removed += 1
    for key in [k for k, v in list(taken.items()) if not v]:
        del taken[key]
    for key in [k for k, v in list(context.items()) if not v]:
        del context[key]
    return removed


def join(pieces):
    """Concatenate solids into one welded mesh."""
    verts, faces, offset = [], [], 0
    for v, f in pieces:
        verts.append(v)
        faces.append(f + offset)
        offset += len(v)
    return glb_cad.weld(np.vstack(verts), np.vstack(faces))


def check_names(taken):
    """A part node only highlights if its name is the one the manual lists.

    The parts list comes from content/assembly_steps.json by way of the
    workbook, and the app matches a clicked name against the node's name, so a
    part named here that the step does not list is a part nobody can click.
    """
    listed = {s["id"]: {split_qty(p)[0] for p in s["parts"]} for s in STEPS["steps"]}
    for step, part in sorted(taken):
        if step not in listed:
            print(f"  unknown step in model_map.json: {step}")
        elif part not in listed[step]:
            print(f"  {step}: '{part}' is not in that step's parts list")


def build(cad_path):
    cad = glb_cad.CadGlb(cad_path)
    taken, context = classify(cad)
    add_fasteners(taken, context)
    check_names(taken)

    # One origin for both files, so the in/out toggle does not jump.
    everything = [v for pieces in taken.values() for v, _ in pieces]
    everything += [v for pieces in context.values() for v, _ in pieces]
    low = np.min([v.min(0) for v in everything], axis=0)
    high = np.max([v.max(0) for v in everything], axis=0)
    centre = (low + high) / 2.0
    print(f"machine {np.round((high - low) * 1000).astype(int).tolist()} mm")

    # Assemble per step, in the order the step ids sort - the order the app's
    # navigation menu puts them in.
    per_step = {}
    for step in sorted(s["id"] for s in STEPS["steps"]):
        parts = {part: join(pieces) for (sid, part), pieces in taken.items() if sid == step}
        ctx = join(context[step]) if step in context else None
        per_step[step] = (parts, ctx)

    # A step that installs a sub-assembly has to show it, and the steps that
    # prepared it are kept out of the running build by preparingStepArray in
    # Model.jsx. Those nodes point at a mesh that is already in the file, so
    # mirroring costs a node and no geometry.
    mirrors = {step: list(sources) for step, sources in MAP.get("reuse", {}).items()}

    titles = {s["id"]: f'{s["id"][:2]}.{s["id"][2]} {s["title"]}' for s in STEPS["steps"]}
    total_tris = 0
    for step, (parts, ctx) in per_step.items():
        t = sum(len(f) for _, f in parts.values()) + (len(ctx[1]) if ctx else 0)
        total_tris += t
        print(f"  {step:32} {len(parts):2d} parts  {t:7d} tris"
              + ("" if parts or ctx else "   (no CAD geometry)"))
    print(f"total {total_tris} triangles")

    for suffix, exploded in (("All_In", False), ("All_Out", True)):
        writer = glb_cad.GlbWriter(
            "OISK Metal 3D Printer assembly manual - tools/build_model.py")
        meshes = {}      # (step, part) -> mesh index, for the mirrors below
        children = {}

        for step, (parts, ctx) in per_step.items():
            kids = []
            # Explode away from the centre of this step's own geometry.
            pool = list(parts.values()) + ([ctx] if ctx else [])
            if pool:
                slow = np.min([v.min(0) for v, _ in pool], axis=0)
                shigh = np.max([v.max(0) for v, _ in pool], axis=0)
                step_centre, reach = (slow + shigh) / 2.0, np.linalg.norm(shigh - slow)
            else:
                step_centre, reach = centre, 0.0

            for part, (verts, faces) in sorted(parts.items()):
                mesh = writer.add_mesh(part, verts - centre, faces, min_primitives=2)
                if mesh is None:
                    continue
                meshes[(step, part)] = mesh
                node = {"name": part, "mesh": mesh, "extras": {"name": part}}
                if exploded:
                    node["translation"] = offset_of(verts, step_centre, centre, reach)
                kids.append(writer.add_node(node))
            if ctx is not None:
                name = f"{step}_structure"
                mesh = writer.add_mesh(name, ctx[0] - centre, ctx[1])
                if mesh is not None:
                    meshes[(step, None)] = mesh
                    kids.append(writer.add_node({"name": name, "mesh": mesh}))
            children[step] = kids

        for step, sources in mirrors.items():
            for source in sources:
                for (sstep, part), mesh in meshes.items():
                    if sstep != source:
                        continue
                    name = part or f"{sstep}_structure"
                    node = {"name": name, "mesh": mesh}
                    if part:
                        node["extras"] = {"name": part}
                    children.setdefault(step, []).append(writer.add_node(node))

        # Every step needs a node even with no geometry of its own: Model.jsx
        # reads the step list out of the model, and a step with no node is a
        # step the navigation menu never shows. The view is not empty - the
        # app draws every step built so far alongside the current one.
        scene = [writer.add_node(
                    {"name": step, "extras": {"name": titles[step]},
                     **({"children": children[step]} if children.get(step) else {})})
                 for step in per_step]

        out = PUB / f"{BASE}_{suffix}.glb"
        size = writer.write(out, scene)
        bare = sum(1 for step in per_step if not children.get(step))
        print(f"{out.name:44} {size / 1e6:6.1f} MB  {len(scene)} steps"
              f" ({bare} with no geometry of their own)")


def offset_of(verts, step_centre, machine_centre, reach):
    """Where a part moves to when the parts-out button is pressed."""
    direction = (verts.min(0) + verts.max(0)) / 2.0 - step_centre
    if np.linalg.norm(direction) < 1e-4:
        direction = (verts.min(0) + verts.max(0)) / 2.0 - machine_centre
    if np.linalg.norm(direction) < 1e-4:
        return [0.0, 0.0, 0.0]
    direction = direction / np.linalg.norm(direction)
    return np.round(direction * (0.12 * reach + 0.02), 5).tolist()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(sys.argv[1])
