# Assembly Manual - OISK Metal 3D Printer

An interactive assembly manual: the machine in 3D, one step at a time, with the
parts of the current step listed beside it and the remarks that belong to it.
Same system as the OLSK Small Laser's manual - React, Vite and three.js, from
**[Online Documentation](https://github.com/satshas/Online-Documentation)** by
InMachines - adapted to this machine.

> **The 3D content is a placeholder.** The 29 steps, their 130 parts, the
> remarks and the how-tos are this machine's and are complete enough to follow.
> What is not this machine's is the geometry: `public/*_All_In.glb` and
> `*_All_Out.glb` are boxes, one per part, named and grouped exactly as the app
> expects. They make the manual run and show what the CAD export has to deliver.
> See [The 3D model contract](#the-3d-model-contract).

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
| `public/content/workbook.json` | remarks and how-to references, per step |
| `public/content/howto.json` | the how-to texts |
| `public/OISK_Metal_3D_Printer_All_In.glb` | placeholder model, assembled |
| `public/OISK_Metal_3D_Printer_All_Out.glb` | placeholder model, exploded |
| `public/101_Wiring_AC.svg`, `public/102_Wiring_DC.svg` | placeholder schematics |

Edit the JSON, run the script, reload. The generated files are tracked so the
manual runs without Python installed.

Two things live in the code rather than the JSON, and have to be kept in step
with it by hand - `src/Components/Model.jsx` holds them at the top:

- `preparingStepArray` - groups of steps shown together, for sub-assemblies
  built on the bench before they go on the machine
- `wiringStepArray` - steps that show an SVG schematic in place of the 3D view

## The 3D model contract

The app does not hold a list of steps. **It reads them out of the GLB**, so the
export is the data. Four rules, all of them load-bearing:

1. **One empty node per step, as a child of the scene.** No mesh on it. Its
   `name` is the step id, its `extras.name` is the title shown in the interface.
   In three.js an empty node loads as an `Object3D`, and that is exactly how the
   app tells a step from a part - so a step must never carry geometry itself.

2. **Step ids are sorted as text.** `011_Frame_Profiles`, `012_...`, `021_...`:
   keep the three-digit prefix and the leading zero or the order breaks.

3. **Parts are the children of a step node, and each has to load as a `Group`.**
   three.js makes a `Group` when a node's mesh has more than one primitive - two
   materials on the body, or the body plus its edge curves. A part that exports
   as a single primitive loads as a `Mesh` and the parts list will not show it.
   The part's `extras.name` is the name in the list.

4. **Two files, same names in both.** `_All_In.glb` has the parts where they
   belong, `_All_Out.glb` has them exploded; the in/out button swaps between
   them and matches parts up by name.

A wiring step needs no geometry in the model, only an empty step node and an
SVG in `public/` named after the step id.

### What has to be done in Fusion

The published CAD cannot be exported into this shape as it stands, and that is
the real work left:

- **`X Axis`, `Y Axis` and `Recoater` are each one merged body.** The MGN12
  guides, the SFU1204 screws, the motors, the belts and the pulleys are not
  components in the model, so they cannot become parts in the manual. They have
  to be modelled as components first.
- **No fasteners are modelled.** Every step that says "bolt this to that" has
  nothing to show for the bolt.
- **The electronics in the CAD are an older CNC laser PCB**, not Control Board
  V2. Steps 092 and 093 need the real board and the drivers.
- **Nothing is grouped by assembly step.** The grouping above has to be built in
  the CAD, because it is what the manual navigates by.

Until then the placeholder stands in, and the manual is already usable as a
written procedure: titles, parts lists, remarks and how-tos are all real.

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
