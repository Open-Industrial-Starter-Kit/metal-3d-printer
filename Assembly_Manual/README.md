# Assembly Manual - OISK Metal 3D Printer

An interactive assembly manual: the machine in 3D, one step at a time, with the
parts of the current step listed beside it and the remarks that belong to it.
Same system as the OLSK Small Laser's manual - React, Vite and three.js, from
**[Online Documentation](https://github.com/satshas/Online-Documentation)** by
InMachines - adapted to this machine.

The 3D is the machine's own geometry, converted from the published STEP model
and regrouped into the 30 assembly steps - see [The 3D model](#the-3d-model).
The two wiring steps show drawn sheets instead of 3D, built around the control
board's real connector layout - see [The wiring sheets](#the-wiring-sheets).

## Running it

```bash
cd Assembly_Manual
npm install
npm run dev        # http://localhost:5173
```

`npm run build` writes `dist/`, `npm run deploy` publishes it to the `gh-pages`
branch, which GitHub Pages serves at
**<https://open-industrial-starter-kit.github.io/metal-3d-printer/>**. That branch
holds only the built site - it is not a development branch, and nothing is merged
into it or out of it.

## Where the content lives

Everything the manual says about this machine is in one file:

```
content/assembly_steps.json      steps, titles, parts, remarks, how-tos
```

`tools/build_content.py` turns it into what the app reads:

```bash
python3 tools/build_content.py
```

| It writes | What it is |
| --- | --- |
| `public/content/workbook.json` | parts, remarks and how-to references, per step |
| `public/content/howto.json` | the how-to texts |

The wiring sheets are built separately, by `tools/build_wiring.py`; see
[The wiring sheets](#the-wiring-sheets).

The 3D model is built separately, by `tools/build_model.py`; see
[The 3D model](#the-3d-model).

Edit the JSON, run the script, reload. The generated files are tracked so the
manual runs without Python installed.

Two things live in the code rather than the JSON, and have to be kept in step
with it by hand - `src/Components/Model.jsx` holds them at the top:

- `preparingStepArray` - groups of steps shown together, for sub-assemblies
  built on the bench before they go on the machine
- `wiringStepArray` - steps that show an SVG schematic in place of the 3D view
- `exceptionArray` - steps shown on their own and left out of the running build.
  `081_Chamber_Panels` is in it: carried forward, the panels would hide the
  cabinet, the board, the drivers and every commissioning step inside a box.
  `content/model_map.json` mirrors them back into `151_Laser_Safety_Check`,
  where the enclosure is the point, so the last two steps show the machine
  closed up.

A sub-assembly built on the bench is shown as a preparing group and then put
back on the machine by a step that installs it. There are three of those pairs,
and the mirrors in `model_map.json` are what make the installing step carry the
geometry forward:

| Prepared on the bench | Fitted at |
| --- | --- |
| 02.1 + 03.1 build cylinder and its Z drive | 03.3 Fit the cylinder assemblies |
| 02.2 + 03.2 reservoir cylinder and its A drive | 03.3 Fit the cylinder assemblies |
| 07.1 + 07.2 galvo mount and scan head | 07.3 Fit the scan head |
| 08.2 + 08.3 door and window | 08.4 Fit the door |

## The 3D model

`public/OISK_Metal_3D_Printer_All_In.glb` and `..._All_Out.glb` are the machine
itself, converted from `cad/Step/OISK Metal 3D Printer.step` and regrouped into
the 30 assembly steps. 817,000 triangles, about 10 MB each.

### Rebuilding it

```bash
cd cad/Step && cat "OISK Metal 3D Printer.step.zip."* > step.zip && unzip step.zip
pip install cascadio scipy numpy                       # OpenCASCADE + the splitter
python3 -c "import cascadio; cascadio.step_to_glb(
    'OISK Metal 3D Printer.step', 'machine.glb',
    tol_linear=1.2, tol_angular=0.7, merge_primitives=True)"
cd ../../Assembly_Manual && python3 tools/build_model.py ../cad/Step/machine.glb
```

The tessellation takes about 80 s and the regrouping about 40 s. `tol_linear`
is the knob: 0.4 mm gives 2.0 M triangles and a 50 MB file, 1.2 mm gives what
is published here. Both GLB files are tracked, so none of this is needed to run
the manual.

### How the regrouping works

The CAD is organised by sub-assembly and the manual by assembly step, and the
two do not line up. Worse, the STEP export welds each sub-assembly into one
unnamed mesh - `Frame` arrives as a single blob called `=>[0:1:1:660]`.

`tools/glb_cad.py` splits every mesh into its **connected solids**. Solids in a
STEP assembly never share a vertex, so edge connectivity recovers them exactly:
that blob comes apart into 93 pieces - 30 x 30 extrusions, 28 corner gussets at
57 x 57, the panels. `Electrics and Electronics` comes apart into the six
CL57T drivers at 26 x 81 x 116, two DIN rails, the back plate and seven cable
drag chains.

`content/model_map.json` then says where each solid goes. A rule matches on the
CAD name path and, where the name is gone, on the bounding box in millimetres
with its sides sorted small to large - so a rule does not depend on how a part
happens to sit in the assembly:

```json
{"why": "six closed-loop drivers, isolated solids on the back plate",
 "path": "Electrics and Electronics:1 / =>*", "dims": [[20,32],[70,90],[105,125]],
 "step": "093_Stepper_Drivers", "part": "CL57T closed-loop driver"}
```

`build_model.py` reports every rule that matched nothing, every solid with
nowhere to go, and every part name that is not in that step's list in
`content/assembly_steps.json` - a part named here but not listed there is a
part nobody can click.

### What is in the model and what is not

Dropped on purpose, 706,000 triangles in all:

- the 247 modelled passives on the PCB - the board itself is kept
- the seven cable drag chains, 176,000 triangles of chain link
- a spare diode head the CAD parks outside the machine

Not in the CAD at all, so listed in the step but greyed out and not clickable:
every cable, lead, gasket, seal, T-nut, the end stops, the gas fittings and
everything the commissioning steps need. 63 of the manual's 135 listed parts
have geometry, drawn by 90 part nodes - a sub-assembly is mirrored into the
step that fits it, so some geometry is named twice.

Two of those 63 are not from the CAD at all. The CAD has no fasteners in it
and **no fastener holes either** - neither the BREP faces cascadio can export
nor a mesh scan of the whole Frame and Housing branch finds a hole in the
M3-M12 range in any panel. So `tools/fasteners.py` builds the ISO 7380 button
heads and the DIN 316 wing bolts from the standards' dimensions, and
`add_fasteners` in `build_model.py` puts them on a pattern derived from the
sheets: round every face that looks outwards, 12 mm in from the edge, at most
220 mm apart, and only where the panel's own triangles say there is metal.
That comes to 96 screws on the housing and 8 wing bolts round the door. It is
indicative, the remarks on steps 08.1 and 08.4 say so, and the quantity in the
parts list is checked against the number placed every build.

Also worth knowing: **the board in the CAD is an older CNC laser PCB**, not
Control Board V2. Step 09.2 shows the board outline, not this machine's board.

### The contract the app expects

The app does not hold a list of steps. **It reads them out of the GLB**, so the
export is the data. Four rules, all of them load-bearing:

1. **One node per step, as a child of the scene, with no mesh on it.** Its
   `name` is the step id, its `extras.name` is the title shown in the
   interface. In three.js a node with no mesh loads as an `Object3D`, and that
   is exactly how the app tells a step from a part - so a step must never carry
   geometry itself. A step with no geometry of its own still gets a node, or it
   vanishes from the navigation menu.

2. **Step ids are sorted as text.** `011_Frame_Profiles`, `012_...`, `021_...`:
   keep the three-digit prefix and the leading zero or the order breaks.

3. **Parts are the children of a step node, and each has to load as a `Group`.**
   three.js makes a `Group` when a node's mesh has more than one primitive, so
   `GlbWriter.add_mesh(..., min_primitives=2)` splits a part's triangles in two.
   A part that exports as a single primitive loads as a `Mesh`, which is how the
   unnamed context geometry of a step is written - drawn, but not a part.

4. **Two files, same names in both.** `_All_In.glb` has the parts where they
   belong, `_All_Out.glb` has them pushed out from the centre of their own step;
   the in/out button swaps between them and matches parts up by name.

The part names in `content/model_map.json` must match the names in
`content/assembly_steps.json`, because the parts list is built from the step
content and highlighting matches a clicked name against the node's name.

A wiring step needs no geometry in the model, only a step node and an SVG in
`public/` named after the step id.

## The wiring sheets

Steps 10.1 and 10.2 show an SVG instead of the 3D view. `public/101_Wiring_AC.svg`
and `public/102_Wiring_DC.svg` are connection diagrams - which cable runs from
which terminal to which device, and what each conductor is for. The circuit
itself stays in `../pcb/MetalPrinter_V2_Schematic.pdf`.

```bash
python3 tools/build_wiring.py        # draws both sheets
```

`tools/svgkit.py` is the drawing kit (boxes, orthogonal wires, cable tags, the
manual's colours). `tools/build_wiring.py` lays out the two sheets. The app
embeds them with `svg-pan-zoom`, so they can be denser than a fixed image:
zoom in on the sheet to read a connector.

### The board is drawn where its connectors really are

The DC sheet draws Control Board V2 to scale, with every connector at its true
position, so a lead leaves the same corner of the board on the sheet as it does
on the bench. Those positions come from the board's own STEP model:

```bash
cd ../pcb/Step && unzip Metal_3D_Printer_PCB.step.zip
pip install cascadio numpy
python3 -c "import cascadio; cascadio.step_to_glb('Metal 3D Pronter PCB Step File20260220.step',
    'pcb.glb', tol_linear=1.0, tol_angular=0.7)"
cd ../../Assembly_Manual
python3 tools/board_from_step.py "../pcb/Step/Metal 3D Pronter PCB Step File20260220.step" \
    ../pcb/Step/pcb.glb content/board_v2.json
```

Two sources are needed because neither is enough on its own. The STEP carries
the **reference designators** - J1, K4, U17 - as PRODUCT names, and each
component's own `SHAPE_REPRESENTATION` holds the `AXIS2_PLACEMENT_3D` that puts
it on the board. cascadio's GLB carries the **geometry** but renames every
occurrence to a number, so it cannot say which body is J1. Designator and
origin from the STEP, footprint from the GLB, matched by containment: 72
designators and a 294 x 170 mm board. `content/board_v2.json` is committed, so
the sheets rebuild without the 51 MB STEP.

What each connector *does* is not in the STEP. That comes from the schematic
sheets, read against the board's silkscreen in
`../pcb/MetalPrinter_V2_IO_Annotated.png` and section 9 of
`../pcb/MetalPrinter_V2_Documentation.md`, and is written out in the `PORTS`
table in `build_wiring.py`.

Worth knowing: the published STEP names **K1 to K4 only**. The galvo's +/-15 V
relays K6 and K7 are on the board and in the schematic, but they are not
designators in that 3D file, so the sheet names them in text rather than
drawing them in place.

### What the sheets say, and where it comes from

| Sheet | Covers | Sources |
| --- | --- | --- |
| 10.1 AC | 230 V inlet, RCCB, B16 breakers, the E-stop and the mains relay, the 24 V supply, protective earth | the BOM's *Electrical cabinet* rows; `../ce/src/CE-02` H11, H15, SF1; CE-04 A05, A07 |
| 10.2 DC | 24 V distribution, the board, drivers, end stops, sensors, and both laser configurations with the interlock chain | `../pcb/MetalPrinter_V2_Documentation.md`; schematic sheets 1-6; `../pcb/V2_ERRATA.md`; the BOM; CE-02 |

Both sheets draw **what is fitted today**. Anything planned but not built -
the door switch, the safety relay and contactors, the second mains circuit -
is drawn dashed and labelled, and anything the sources do not settle says *to
confirm* rather than guessing. Each sheet ends with a notes panel that states
plainly what it is honest about: the single-channel E-stop, the one cartridge
fuse, the jumpers that still bypass the door interlock.

## How-tos

`/HowTo/<id>`, opened from the buttons under a step's parts list.

| Id | Technique | 3D |
| --- | --- | --- |
| H1 | Insert a T-nut | yes |
| H2 | Use a lock nut | yes |
| H4 | Set a set screw | yes |
| H10 | Use automatic fasteners | yes |
| H20 | Fit a PTFE insert | text only |
| H21 | Set the recoater blade | text only |
| H22 | Handle 316L powder | text only |
| H23 | Purge the chamber | text only |

The four with 3D come from the OLSK laser's manual, which uses the same
fasteners. The four text-only ones are this machine's own and render through
`src/pages/TextOnly.jsx`. To give one a 3D sequence, copy `src/pages/H1.jsx`,
point `useGLTF` at the new animated GLB, and route the id in
`src/HowToSection.jsx`.

## What was changed from the laser's copy

- the two machine models, the step grouping, the titles and the package identity
- **content comes from this repository, not from a Google Sheet.** The laser's
  manual fetches its remarks and how-tos from two Google Sheets with an API key
  in the source. This one reads `public/content/*.json`, generated from
  `content/assembly_steps.json`, so the text is versioned with the machine and
  the manual works offline. The loaders are otherwise untouched: they still
  expect the shape the Sheets API returns, so a sheet URL can be put back in
  their place by editing one string in each of four files.
- **the parts list comes from the step content, not from the model.** Upstream
  it is read off the GLB, which would mean a part with no geometry is a part
  the manual never mentions - and the CAD has no body for a cable, a gasket or
  a bag of T-nuts. `Model.jsx` now reads the list from the workbook and asks
  the model only which of those names it can highlight; `PartsList.jsx` greys
  out the rest instead of making them buttons
- `Bounds margin` raised from 0.85 to 1.7. The machine is 1.83 m tall and ran
  off the top and bottom of the view at the margin this app shipped with
- how-to pages H3, H5, H6, H7, H8, H9 and H11 were removed - they are the
  laser's techniques (mirrors, lens, teflon tape) or they pointed at a
  placeholder model
- `vite-plugin-glsl` removed. Nothing here imports a `.glsl` file, and the
  plugin rewrote `index.html` - it stripped the `//` out of the script URLs -
  which made `npm run build` fail
- `three-mesh-bvh` pinned to `^0.5.24`. The `^0.7.4` the laser asks for needs
  three >= 0.151, this app is on three 0.148, and `npm install` refuses to
  resolve the two

## License

The manual software is **GPLv3**, as the upstream
[Online Documentation](https://github.com/satshas/Online-Documentation) is;
see `../LICENSES`. The step texts, remarks and how-to texts are part of this
machine's documentation and are released under
[CC BY-SA 4.0](../LICENSE_CC_BY_SA_4.0.txt) with the rest of it.

Design and architecture of the documentation system: Liane Sayuri Honda and
Marc Kohlen, for [InMachines Ingrassia GmbH](https://www.inmachines.net/).
