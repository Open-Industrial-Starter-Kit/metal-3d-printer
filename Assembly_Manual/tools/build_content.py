#!/usr/bin/env python3
"""Build the manual's data files and placeholder 3D models.

Reads content/assembly_steps.json and writes

    public/content/workbook.json     step remarks and how-to references
    public/content/howto.json        the how-to texts
    public/<basename>_All_In.glb     placeholder model, assembled
    public/<basename>_All_Out.glb    placeholder model, exploded
    public/<wiring step>.svg         placeholder wiring schematics

The two JSON files carry the same shape the Google Sheets API returns
({"values": [[...], ...]}), so the app's loaders are unchanged and a sheet URL
can be put back in their place without touching anything else.

The GLB files are PLACEHOLDERS: one box per part, named and grouped exactly as
the app expects, so the step menu, the parts list and the in/out toggle all work
before the real CAD export exists. Replace them with the Fusion export described
in README.md - same file names, same step and part names.
"""

import json, struct, pathlib, hashlib

HERE = pathlib.Path(__file__).resolve().parent.parent
SRC = HERE / "content" / "assembly_steps.json"
PUB = HERE / "public"

data = json.loads(SRC.read_text())
steps = data["steps"]
base = data["model_basename"]

# The navigation menu sorts the TITLES as text (stepsNamesNavi.sort() in
# Model.jsx), so a title has to carry its number or the menu comes out
# alphabetical - "A drive" first and "First test print" in the middle. The
# number is zero-padded for the same reason: "10.1" sorts before "2.1".
def display_title(step):
    sid = step["id"]
    return f'{sid[:2]}.{sid[2]} {step["title"]}'

for s in steps:
    s["display_title"] = display_title(s)

# ----------------------------------------------------------------- workbook
# Column 1 (B) starts a step, column 10 (K) is a remark, column 12 (M) is a
# how-to id. The loader skips the first two rows and keys steps by position, so
# the order here has to match the step order the app sorts to - which is the
# text order of the step ids.
WIDTH = 13
def row(**kw):
    r = [""] * WIDTH
    for k, v in kw.items():
        r[int(k[1:])] = v
    return r

values = [
    row(c0="OISK Metal 3D Printer - assembly manual workbook"),
    row(c0="No.", c1="Step id", c2="Title", c10="Remark", c12="How To"),
]
for n, s in enumerate(sorted(steps, key=lambda s: s["id"]), 1):
    remarks = s.get("remarks", []) or [""]
    howtos = s.get("how_to", []) or []
    lines = max(len(remarks), len(howtos), 1)
    for i in range(lines):
        values.append(row(
            c0=str(n) if i == 0 else "",
            c1=s["id"] if i == 0 else "",
            c2=s["display_title"] if i == 0 else "",
            c10=remarks[i] if i < len(remarks) else "",
            c12=howtos[i] if i < len(howtos) else "",
        ))
# The loader pushes a step's rows only when the NEXT step starts, so the last
# real step needs a row after it or its remarks never appear.
values.append(row(c0="", c1="END", c2="end of workbook"))

(PUB / "content").mkdir(parents=True, exist_ok=True)
(PUB / "content" / "workbook.json").write_text(json.dumps({"values": values}, indent=1))

# ----------------------------------------------------------------- how-tos
# Column 0 is the id, column 1 the title, column 3 the text.
ht = [["id", "title", "", "text"]]
for hid, title, text in data["how_to"]:
    ht.append([hid, title, "", text])
(PUB / "content" / "howto.json").write_text(json.dumps({"values": ht}, indent=1))

# ----------------------------------------------------------------- GLB
BOX_V = [(-.5,-.5,-.5), (.5,-.5,-.5), (.5,.5,-.5), (-.5,.5,-.5),
         (-.5,-.5, .5), (.5,-.5, .5), (.5,.5, .5), (-.5,.5, .5)]
BOX_I = [0,1,2, 0,2,3, 4,6,5, 4,7,6, 0,4,5, 0,5,1,
         1,5,6, 1,6,2, 2,6,7, 2,7,3, 3,7,4, 3,4,0]

def jitter(name, lo, hi):
    h = int(hashlib.sha1(name.encode()).hexdigest()[:8], 16)
    return lo + (h % 1000) / 1000.0 * (hi - lo)

def build_glb(exploded):
    pos = b"".join(struct.pack("<3f", *v) for v in BOX_V)
    idx = b"".join(struct.pack("<H", i) for i in BOX_I)
    pad = (4 - len(pos) % 4) % 4
    buf = pos + b"\x00" * pad + idx
    idx_off = len(pos) + pad

    nodes, scene_children = [], []
    spread = 2.4 if exploded else 1.0
    n_steps = len(steps)
    for si, s in enumerate(sorted(steps, key=lambda s: s["id"])):
        part_ids = []
        y = 0.08 + si * (1.45 / max(n_steps - 1, 1))
        for pi, part in enumerate(s["parts"]):
            sx = jitter(part + "x", 0.05, 0.13)
            sy = jitter(part + "y", 0.03, 0.08)
            sz = jitter(part + "z", 0.05, 0.13)
            x = (-0.30 + (pi % 5) * 0.15) * spread
            z = (-0.22 + (pi // 5) * 0.15) * spread
            part_ids.append(len(nodes))
            nodes.append({
                "name": part.replace(" ", "_"),
                "mesh": 0,
                "translation": [round(x, 4), round(y, 4), round(z, 4)],
                "scale": [round(sx, 4), round(sy, 4), round(sz, 4)],
                "extras": {"name": part},
            })
        scene_children.append(len(nodes))
        nodes.append({"name": s["id"], "children": part_ids,
                      "extras": {"name": s["display_title"]}})

    gltf = {
        "asset": {"version": "2.0",
                  "generator": "OISK Metal 3D Printer assembly manual - placeholder builder"},
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": scene_children}],
        "nodes": nodes,
        # Two primitives per part, so three.js loads each part as a Group -
        # which is what the parts list looks for.
        "meshes": [{"name": "placeholder_box", "primitives": [
            {"attributes": {"POSITION": 0}, "indices": 1, "material": 0},
            {"attributes": {"POSITION": 0}, "indices": 1, "material": 1},
        ]}],
        "materials": [
            {"name": "body", "pbrMetallicRoughness": {"baseColorFactor": [0.92, 0.92, 0.92, 1.0]}},
            {"name": "edge", "pbrMetallicRoughness": {"baseColorFactor": [0.80, 0.80, 0.80, 1.0]}},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(BOX_V), "type": "VEC3",
             "min": [-0.5, -0.5, -0.5], "max": [0.5, 0.5, 0.5]},
            {"bufferView": 1, "componentType": 5123, "count": len(BOX_I), "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos), "target": 34962},
            {"buffer": 0, "byteOffset": idx_off, "byteLength": len(idx), "target": 34963},
        ],
        "buffers": [{"byteLength": len(buf)}],
    }

    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    bn = buf + b"\x00" * ((4 - len(buf) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(bn)
    out = struct.pack("<III", 0x46546C67, 2, total)
    out += struct.pack("<II", len(js), 0x4E4F534A) + js
    out += struct.pack("<II", len(bn), 0x004E4942) + bn
    return out

for suffix, exploded in (("All_In", False), ("All_Out", True)):
    p = PUB / f"{base}_{suffix}.glb"
    p.write_bytes(build_glb(exploded))
    print(f"{p.name:44} {p.stat().st_size:>7} bytes")

# ----------------------------------------------------------------- wiring SVG
SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450" width="800" height="450">
  <rect width="800" height="450" fill="#e9e9e9"/>
  <text x="400" y="200" text-anchor="middle" font-family="Barlow, sans-serif"
        font-size="26" fill="#31455b">{title}</text>
  <text x="400" y="240" text-anchor="middle" font-family="Barlow, sans-serif"
        font-size="16" fill="#777">Placeholder. The machine wiring schematic is in preparation</text>
  <text x="400" y="266" text-anchor="middle" font-family="Barlow, sans-serif"
        font-size="16" fill="#777">(see the repository README, Files).</text>
</svg>
"""
for sid in data["wiring_steps"]:
    title = next(s["title"] for s in steps if s["id"] == sid)
    (PUB / f"{sid}.svg").write_text(SVG.format(title=title))
    print(f"{sid}.svg written")

print(f"workbook.json: {len(values)} rows for {len(steps)} steps")
print(f"howto.json:    {len(ht) - 1} how-tos")
