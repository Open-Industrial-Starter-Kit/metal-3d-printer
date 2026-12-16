#!/usr/bin/env python3
"""Build the manual's data files.

Reads content/assembly_steps.json and writes

    public/content/workbook.json     step parts, remarks and how-to references
    public/content/howto.json        the how-to texts
    public/<wiring step>.svg         placeholder wiring schematics

The two JSON files carry the same shape the Google Sheets API returns
({"values": [[...], ...]}), so the app's loaders are unchanged and a sheet URL
can be put back in their place without touching anything else.

The 3D model is built separately, by tools/build_model.py, out of the STEP
export in cad/Step. This script does not touch it.
"""

import json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from parts import split_qty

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
# Column 1 (B) starts a step, column 3 (D) a part count, column 4 (E) a part
# name, column 10 (K) a remark, column 12 (M) a how-to id. The loader skips the
# first two rows and keys steps by position, so the order here has to match the
# step order the app sorts to - which is the text order of the step ids.
#
# The parts belong here and not in the 3D model. The CAD has geometry for most
# of the machine but none at all for a cable, a gasket or a bag of T-nuts, and
# a step's parts list is the manual's statement of what the step needs, not a
# report of what somebody happened to model.
WIDTH = 13
def row(**kw):
    r = [""] * WIDTH
    for k, v in kw.items():
        r[int(k[1:])] = v
    return r

values = [
    row(c0="OISK Metal 3D Printer - assembly manual workbook"),
    row(c0="No.", c1="Step id", c2="Title", c3="Qty", c4="Part",
        c10="Remark", c12="How To"),
]
for n, s in enumerate(sorted(steps, key=lambda s: s["id"]), 1):
    remarks = s.get("remarks", []) or [""]
    howtos = s.get("how_to", []) or []
    bits = [split_qty(p) for p in s.get("parts", [])]
    lines = max(len(remarks), len(howtos), len(bits), 1)
    for i in range(lines):
        values.append(row(
            c0=str(n) if i == 0 else "",
            c1=s["id"] if i == 0 else "",
            c2=s["display_title"] if i == 0 else "",
            c3=str(bits[i][1]) if i < len(bits) else "",
            c4=bits[i][0] if i < len(bits) else "",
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
