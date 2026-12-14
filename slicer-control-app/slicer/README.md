# `slicer/` — the LPBF slicer

This is the OLOS metal-printing slicer, vendored from
[OLOS-metal-3d-printer](https://github.com/Open-Industrial-Starter-Kit/OLOS-metal-3d-printer)
and adapted to this machine. GPL-3.0; the upstream licence is kept at
`olos/OLOS-LICENSE.txt`, and this repository already carries
`LICENSES/GPL-3.0-or-later.txt`.

## Layout

| Path | What it is |
| --- | --- |
| `olos/prusa_slicer.py` | The engine, 6378 lines, vendored essentially unchanged. Masks → scan paths → G-code. |
| `olos/slicers_shared_methods.py` | 831 lines: per-zone exposure, the recoat routine, the init block, bounds clamping. |
| `olos/shim.py` | The four OLOS server pieces the engine imports, and nothing else. |
| `olos/binary.py` | Finds the PrusaSlicer CLI the engine shells out to. |
| `params.py` | The slicing-parameter contract: all 230 keys the engine reads, and their defaults. |
| `model.py` | Reading a model file: footprint, triangles for the viewer, whether it fits the bed. |
| `job.py` | Running a slice: assembles the parameters, reports progress, checks the output. |
| `schema.py` | The same parameters as a table the interface builds itself from: labels, groups, units, ranges, choices, help. |
| `retarget.py` | Translates the engine's output into this machine's `M610`/`M611`/`M600` block dialect. |
| `post.py` | The two routes to the machine, and the pre-flight checks that decide if a program will run. |
| `preview.py` | Scan paths back out of a program, in bed coordinates, for the toolpath view. |
| `profiles.py` | Saving and loading settings, and reconciling an old profile with the current schema. |
| `test_retarget.py` | Regression tests for that translation. `python3 -m slicer.test_retarget` |
| `test_slice.py` | End-to-end: model in, routed blocks out. `python3 -m slicer.test_slice` |
| `test_schema.py` | That the table, the defaults and the engine agree. `python3 -m slicer.test_schema` |
| `test_model.py` | Reading models, and the bed-fit check. `python3 -m slicer.test_model` |
| `test_post.py` | Coordinate resolution and the envelope check. `python3 -m slicer.test_post` |
| `test_preview.py` | That both routes preview the same part. `python3 -m slicer.test_preview` |
| `test_profiles.py` | Profile round-trips and schema drift. `python3 -m slicer.test_profiles` |

## What had to change, and why

**The engine is standalone; its server coupling was five constants.** Upstream
it lives inside a FastAPI application, importing `core.constants`,
`utils.tmp_files_manager`, `utils.image_to_gcode_helper` and
`utils.websocket_json_data`. Measured rather than assumed, the engine touches
five constants from the first, one method from the third, and one message
builder from the fourth. `olos/shim.py` supplies exactly those, so the engine
runs in a PySide6 desktop app with no server, no websocket and no event loop.
The two engine files are otherwise byte-identical to upstream apart from their
import lines, which is what keeps them updatable.

**`autotrace` was a dead dependency.** It is imported at module scope upstream
and used in exactly one method, `_generate_svg_contour`, which nothing calls —
contours come from shapely and `cv2.findContours` instead. The import is now
lazy, inside that method, so a native-library dependency is not mandatory for
an unreachable path. `opencv-python-headless` is used rather than
`opencv-python`: the latter ships its own Qt plugins, which clash with PySide6.

**PrusaSlicer is not vendored.** Upstream bundles
`slicers/PrusaSlicer/prusa-slicer-console.exe` and hardcodes that path. It is
Windows-only — there is no macOS or Linux build under `slicers/` — so on this
host it cannot resolve at all. `olos/binary.py` searches `$OISK_PRUSA_SLICER`,
then the platform's standard install location, then `PATH`, and raises with an
install hint instead of failing inside `subprocess.run`.

## The machine-level problem: OLOS has no galvo

This is the part that is not a port but a translation.

**OLOS scans with the gantry.** The word "galvo" appears once in its
repository, in a photo caption, and nowhere in its code. Its output is a single
stream of single-coordinate-system GRBL: `G53` to a bed reference, `G92` to
zero there, then `G0`/`G1` with `M3`/`M5` gating. A scan path *is* an XY move,
because the laser is carried by the gantry.

**This machine has two XY systems** — the gantry on CPU-A and the mirrors on
CPU-C — and a job file says which one it is addressing with `M610`/`M611`/`M600`
(firmware/CPU-B/README.md §5.13.2.1). Fed OLOS's output directly, CPU-B would
route every scan path to the gantry and try to drag the optical head along the
toolpath at the marking feedrate.

`retarget.py` does the split, and it reads from the axis letters rather than
guessing at intent, because the two systems use disjoint ones:

- `G53` is machine-coordinate positioning — bed reference, parking, recoater
  throw. Stage.
- `Z` build piston, `A` powder reservoir, `B` blade recoater. Stage. **OLOS uses
  the same three letters for the same three things as this machine**, which is
  why its recoat routine transfers unchanged — the one piece of luck here.
- `G0`/`G1` with only `X`/`Y`/`F` inside the gated section. Galvo.
- `M3`/`M5` travel with the scan.

Two lines needed care, and both would have failed silently rather than loudly:

- **`G92` cannot be dropped wholesale.** `G92 X0 Y0` sets the gantry work
  origin and is redundant once coordinates are mapped into the field. But
  `G92 Z0` and `G92 A0` reset the piston and reservoir origins to where they
  physically are, and the routine then issues `G1 Z<layer_height>` as a *single
  step up from there*. Drop them and every layer commands the same absolute
  0.075 mm, so the bed never descends past layer one.
- **A bare `G1 F3000` is a modal feedrate belonging to its run.** In the recoat
  routine those set the parking and recoater-throw speeds. Drop them and the
  recoater throws at the powder reservoir's `F50` — sixty times too slow.

### Two recoat routines, one per route

`generate_routine_block()` emits a different routine depending on
`stage_moves_xy`, which the route sets (`Post.stage_moves_xy`; `GalvoPost`
declares `False`). It is a runtime key, not a control — which routine to emit
follows from the route, so there is nothing for an operator to pick, and the
two gantry-only settings (`bed_offset_x`, `bed_offset_y`) hide themselves on
the galvo route through the same value.

**The routine is this machine's, not upstream's.** It is checked line for line
against the hand-written routine that has actually been run here
(`ROUTINE.txt`, 2026-12-07), and the header of
`olos/slicers_shared_methods.py` quotes that file in full. Directions and three
of the four positions matched already; three *speeds and one position* were
upstream's and are corrected to it — parking feed 10000 → **5000**, recoater
feed 6000 → **1500**, recoater home −54.5 → **−4.5**, which is 50 mm closer to
home than the blade was being parked.

| | gantry | galvo |
| --- | --- | --- |
| parks `X`/`Y` clear of the blade | every layer | **once, in the init block** |
| returns to the bed reference, `G92 X0 Y0` | yes | — |
| init block | bed reference + `G92` | the park, and nothing else |
| reservoir `A`, piston `Z`, blade `B` | yes | yes |

The gantry route carries the optics on the gantry, so it has to be somewhere
definite before and after each sweep. The galvo route scans with mirrors over a
fixed field, so the gantry is not in the layer at all — but it still has to be
*out of the blade's way*, which is what the real routine's comment says the
parking position is for ("safe parking position for X to actuate the
recoater"). Since it never moves again, it goes there once at the top of the
program instead of 263 times: the 530 mm per layer this route saves is the
return trip, not the park.

That split was wrong in both directions until 2026-12-07, and each half was
invisible on its own:

- The galvo init block was **empty**, so nothing parked the gantry and it
  recoated from wherever it was last left — possibly in the blade's path.
- Every layer still ended with `G1 X0 Y0 F<parking_feed>`, which comes from
  `generate_gcode_for_layer` rather than from the routine and so survived the
  `stage_moves_xy` split. It commands the **work** origin, and this route sets
  no work origin, so the gantry travelled to wherever `G54` zero happened to
  be, once per layer, for nothing. `test_slice.py` now checks for both.

A side effect worth knowing: a galvo program's only `X`/`Y` is one `G53` park,
so grblHAL's inherited Piccola travel limits on those axes (`$130`/`$131` =
150/150) have almost nothing to refuse — though −395.5 is outside them, so that
one line will need the real travel values once homing is configured and `$20=1`
starts being enforced. `$134` = 200 against a B stroke of 350.5 mm is in the
same position.

**Coordinates are offset, never scaled.** OLOS scan paths run in bed
coordinates on a 96 mm circular bed. The galvo field here is 250 × 250 mm
(`X_MAX_POS_MM`, firmware/CPU-C/galvo_test_with_relays.cpp), so the bed fits
inside a single field and **no stage tiling is required** — the gantry does not
move during a scan. The bed is centred: bed 0..96 → field 77..173.

## Not done yet

- ~~**No Slicer-tab UI.**~~ The Slicer tab now holds both routes. See
  `ui/slicer_panel.py`, `ui/slicer_form.py` and `ui/pages/cam.py`.

- **Nothing has been printed.** Everything below the machine is exercised and
  tested; nothing has run on hardware, and the two blockers are in the next
  section.
- ~~**Never run end to end.**~~ It runs. A 20×20×5 mm box slices in 0.3 s;
  two 15 mm cubes at 0.05 mm give 55 layers and 32,755 moves in 1.1 s, about
  20 ms per layer. `test_slice.py` covers it and skips without PrusaSlicer.
- **The field map is nominal.** `retarget.py` centres the bed in a 250 mm field
  on the same nominal linear mm scale CPU-C uses. There is no distortion table,
  and the field has not been calibrated against the bed.
- **Bed geometry is OLOS's.** `DEFAULT_BED_MM = 96` and the machine defaults in
  `slicers_shared_methods.py` (parking X −395.5, recoater −405, bed reference
  −238.5/−158) are upstream's numbers. They match this machine's envelope
  closely enough to be plausible, and have not been checked against it.

## What running it for the first time changed

Nothing here was found by reading the code. Each of these took a real slice.

**PrusaSlicer's command line was wrong off Windows.** `--sw-renderer` does not
exist in 2.9.7 — it answers `Unknown option`, prints its usage and exits 1.
`--single-instance` is the dangerous one: its own help says the arguments are
handed to a running GUI instance, so with PrusaSlicer open the request goes to
that window, the process returns 0, and `--output` is never written. Both are
gone. `olos/binary.py` keeps a per-platform flag hook, deliberately empty.

**Its errors were being swallowed.** The engine ran with `check=True` and
discarded stderr, so a refused model surfaced as a `CalledProcessError` printing
a twenty-argument command line. The cause of the one that cost most time —
`Loading of a model file failed`, returned for an STL whose facet normals are
all zero — was on the discarded stream. PrusaSlicer accepts such a file for some
geometries and not others: a 20×20×5 box loads, a 15×15×3 box does not. Operators
do arrive with files like that, so the message is now carried through.

**The SL1 archive is verified.** PrusaSlicer is a GUI binary with a CLI mode and
has several ways to exit 0 having written nothing. The archive is checked for
existence, size and zip-ness before the engine opens it.

**The gantry's parking move was going to the mirrors.** Every layer ends with
`G1 X0 Y0 F10000` — the gantry parking before the recoat — and the retargeter
read the X/Y and mapped it into the field as `G1 X77 Y77 F10000`. So every layer
the mirrors swept to the corner of the field for no reason, and the gantry never
parked before the recoater threw. The classifier now takes the laser gate, and
uses the same definition of a parking move the engine itself uses: within
0.0001 mm of the work origin.

**`layerHeight` defaults to 1 mm upstream.** That is kept, because this module's
job is to reproduce OLOS faithfully, but it is not a usable LPBF layer — powder
layers are 0.02–0.1 mm and the proven files on this machine step 0.075 mm.
`params.LAYER_HEIGHT_MM_RANGE` is there so the UI does not present the inherited
default as a suggestion.

## Two things the engine does that look like bugs and are not

**`M9`/`M2` are never emitted.** `slice_model` forces `visicut_style = True`, and
the end-of-job write is gated on that being false. The program still ends safely
— `M5`, then a return to the work origin — it just carries no program-end code.

**Three post-processors are unreachable.** `visicut_style` also takes the early
return in `generate_gcode_for_layer`, so `hard_gate_laser_motion` and
`enforce_m5_guarded_long_travel` never run on this path. What that branch *does*
guarantee is worth knowing, because the routing depends on it: exactly one
`M3` … `M5` per layer, infill and contour inside the same pairing, and the park
after the `M5`.

## The settings table

`schema.py` carries all 220 parameters as rows: label, group, type, unit, range,
choices and help text. The interface is built by walking it, so the gantry and
galvo panels are the same widget instantiated twice over the same rows — which
is the only way 220 settings get an interface without being typed out twice and
drifting apart.

It is **extracted from OLOS's own interface**, not written: labels from the
captions and `label=` attributes in `PrusaSettings.vue`, groups from the
`q-expansion-item` each control sits in, units and ranges from the `suffix`,
`min`, `max` and `step` attributes, choices from the `q-btn-toggle` option
arrays (which carry both the engine's value and the text to show), and help from
`PRINTING_SETTINGS_ASSISTANT_MESSAGES`. Hand-authoring 220 labels would mean
inventing names for machine behaviour someone else already named, and getting
some of them quietly wrong.

Getting the extraction right took three passes, and each wrong pass was wrong in
a way that would have shipped:

- **Attributes were read from a line window** around each `v-model`, which
  picked up neighbouring controls'. `bed_offset_x` came out labelled `mm/min`
  and `grid_clearance` as `deg`. Attributes are now read from the control's own
  tag only.
- **The group stack never popped** on `</q-expansion-item>`, so controls sitting
  between sections — `solid_mode_enabled` and the two engraving settings are at
  the template root — were filed under whichever section closed last.
- **Tooltips were taken by proximity**, which steals the previous control's
  help. A wrong tooltip is worse than none, because it confidently describes a
  different setting. They are now paired with the caption they belong to, plus
  an exact name match against the constants table (`INFILL_POWER` →
  `infill_power`). That is 36 of 196, correctly attributed, rather than 50-odd
  with some lying.

Three groups of keys needed more than extraction:

- **14 are ours.** The bed, parking position, powder reservoir, recoater and
  raster resolution. OLOS hardcodes these in its handler and never shows them,
  which is reasonable for one fixed machine and useless here — they are exactly
  the numbers that differ between its printer and this one.
- **32 are exposed nowhere.** `surface_skin_*`, `internal_floor_support_*` and a
  few derived values are read by the engine, defined in `constants.ts`, and
  absent from the form. They sit under *Advanced*, marked as defaults that are
  the only values they have ever run with.
- **3 are hidden on purpose.** `is_hollowing_enabled`, `is_support_enabled` and
  `is_pad_enabled` are inside `v-if="false"` sections upstream, so they are
  always off. That is right for powder-bed fusion — loose powder supports the
  part — and the detail settings behind those flags never reach the engine.
  They are kept in the table with `hidden=True` so the reason is recorded.

`test_schema.py` asserts the table, `params.py` and the engine agree: same keys,
same defaults, every choice offering its own default, no control for a key the
engine ignores, nothing editable unreachable through the groups, and a built
`slicing_data` satisfying every lookup the engine makes. Two generated tables
describing the same thing is exactly where drift goes unnoticed.

## Reading a model

`model.py` is separate from `job.py` for a measurable reason: importing the
engine costs `cv2`, `shapely` and six thousand lines of slicer, and the
interface needs none of that to list a file and draw it. Importing
`slicer.model` alone pulls in numpy and nothing else.

**STL is parsed here**, binary and ASCII. The binary/ASCII decision is file
length arithmetic — `84 + 50n` — not a `solid` prefix, because binary STLs
routinely carry that word inside their 80-byte comment header and sniffing for
it sends them down the text path to parse as zero vertices.

**3MF, OBJ and AMF are measured by PrusaSlicer**, via `--info`. That costs a
subprocess and means the file dialog can offer what the engine can actually
slice, instead of refusing files it handles perfectly well. They arrive without
triangles and so get no 3D preview; the alternative was writing three more mesh
parsers. `--info` also reports `manifold` and `number_of_parts`, which is worth
having for STL too — `load(path, inspect=True)` asks for it, and
`Model.warnings()` turns a non-manifold mesh or a multi-part file into something
the operator sees before printing rather than after.

**The bed-fit check runs before the slice, and only warns.** The engine checks
this too, in `_validate_region_on_bed`, but it raises part-way through — after
PrusaSlicer has run and layers are being traced. It treats the bed as a circle
of radius `min(width, height) / 2`, because this machine's bed is round.

The difference that matters: the engine tests each layer's **actual geometry**
against that circle, and all `model.py` has is the bounding box. A 70 mm disc on
a 96 mm bed fits the circle exactly, and its bounding box corners reach 49.5 mm
where the radius is 48. So the box overhanging is reported as a warning, never a
refusal — a hard check there would reject parts that slice fine. A part wider
than the bed is a refusal, because no placement saves it.

## Scaling, mirroring and rotating

`transform.py`, and the bar above the 3D view. A `Transform` is a per-axis scale,
three mirror flags and three rotation angles, applied scale → mirror → rotate X,
Y, Z.

**It is applied twice, deliberately.** `Model.transformed()` runs it over the
triangles for the view, the size line and the bed check; `job.slice_model()` runs
it again to **bake an STL** that PrusaSlicer is then handed. Both go through the
same `Transform.apply()`, which is the only reason the preview can be trusted as
a preview rather than an illustration.

**Why bake rather than pass CLI flags.** PrusaSlicer has `--scale` and
`--rotate`, so two thirds of this could have been flags. It has **no mirror
flag**, so some geometry had to be rewritten regardless. The deciding reason is
different, though: `model_size` is passed to the engine *separately* from the
file and sets the mask's physical scale, so flags would leave two descriptions of
one part to keep in step — and a wrong footprint scales every output coordinate
silently, which is the failure this module's neighbour already warns about.
Baking leaves one file, measured the way an untouched file is measured.

**A mirror reverses triangle winding, and that is not cosmetic.** Mirroring an
odd number of axes reverses handedness, so every facet normal ends up pointing
into the solid. PrusaSlicer decides inside from outside by those normals, and
hollowing or supports on an inside-out mesh fail in ways that look like a slicer
bug rather than a bad input. `apply()` reverses the vertex order of every
triangle when the matrix determinant is negative; two mirrors are a rotation, so
the winding is left alone there. `test_transform.py` checks all three cases by
signed volume.

The writer computes facet normals rather than writing zeros, because this build
of PrusaSlicer refuses an all-zero-normal STL inconsistently and by geometry (see
*Two things the engine does that look like bugs and are not*).

Rotation is about the mesh's bounding-box centre, so a part turns where it
stands instead of swinging away from where the operator last saw it.

**STL only**, for the reason in *Reading a model*: the other formats arrive
without triangles. `can_transform()` is what the interface asks, so a control
that cannot reach the slicer is never offered.

The baked file goes beside the output as `.<name>.transformed.<digest>.stl` and
is removed in a `finally`. The digest is `hashlib`, not `hash()` — Python
randomises string hashing per process, so `hash()` would give a crashed run's
leftover a new name on every retry and quietly pile up a directory of them.

## What stops a sliced program running today

**Nothing refuses one any more, on either side.** This section used to list two
blockers; both are closed, and what replaces them is one thing the operator
does by hand and one set of numbers nobody has measured.

*Closed — CPU-B's soft limits.* They were Piccola's — X 0…143, Y −145…0,
Z −70…0 — and OLOS's bed reference, `G53 X-238.5 Y-158.0`, is outside them, so
`evaluateAndApplySoftLimitsForOutgoingLine` rejected it; on the job path a
rejection calls `stopJobWithReset()` and returns **without sending the app any
error**, so the machine stopped at line two and said nothing. `Config.h` now
carries `SOFT_LIMITS_ENABLED false`, which gates `isWithinSoftLimitRange()`,
the jog-to-limit and the upload bounds check, and `post.SOFT_LIMITS_ENFORCED`
follows it. Checked at every call site: nothing on either side can refuse an
upload or a job line today. Both sides keep the machinery for when this
machine's envelope is measured; the hard limit switches are the backstop.

*Closed — the build piston's direction.* OLOS steps `G1 Z<layer_height>` after
`G92 Z0`, climbing one layer height per layer, and the inherited envelope said
zero was the top with down negative — which would have driven the piston up
into the blade. The machine's own routine answers it: `G1 Z0.05 F50` after
`G92 Z0`, **positive**, and it has been run. OLOS's convention is this
machine's; the envelope's sign was Piccola's. Nothing is inverted, and
`post.py` now reports the total piston travel as a fact rather than a question.

**The laser is armed by hand, deliberately.** A sliced program contains no
arming step and will not be given one. `M3` inside an `M611` block reaches
CPU-C's interpreter, which drives the gate (`Laser_MOD+`) and the analog
setpoint (`Laser_PWM`) — but **not** `Laser_EN`. That line is raised only by
the operator, with the **Arm laser** button (`setLaserArmed`), and it latches
until they clear it or the run ends. So a job gates a laser somebody has
already armed, and an unarmed machine traces its whole geometry dark.

Until 2026-12-14 there was no such button: `Laser_EN` was asserted only for the
length of a hand-held `laserTest` burst and withdrawn on release, so **every job
ran unarmed** — mirrors scanning, gate toggling, setpoint tracking `S`, and no
light. A hand shot worked and a 131-layer cube produced nothing. The arm has to
outlive a build, which is why it is a latch when everything else touching
emission here is a dead-man. Powering the head and arming it stay separate
operator actions on a Class 4 200 W source, for both lasers; the program's job
is the geometry.

**The exposure numbers are a starting point, not a parameter set.**
`GalvoPost.default_overrides` opens the galvo panel at 400–800 mm/s and
60–75 % power, from the published 316L window for a ~200 W fiber source.
Nothing there is calibrated on this machine, and the field map it scans over is
still nominal (see *Not done yet*). They exist so the panel does not open
holding OLOS's gantry speeds — measured before they did, a real slice came out
carrying nothing but `F2000` and `F3000`, which CPU-C would have obeyed
literally at 33–50 mm/s: around nine times the linear energy an LPBF parameter
set runs at, into a melt pool dwelling nine times longer.

## The interface

| Path | What it is |
| --- | --- |
| `ui/pages/cam.py` | The Slicer tab: two routes behind a mode switch. |
| `ui/slicer_panel.py` | One slicer: model, settings, slice, preview, save, send. |
| `ui/slicer_form.py` | The settings form, generated from `schema.py`. |
| `ui/test_slicer_ui.py` | Headless checks. `QT_QPA_PLATFORM=offscreen python3 -m ui.test_slicer_ui` |

The two panels are the same widget built twice, differing only in the `Post`
they are given. They keep **separate settings and separate profiles**: the galvo
marks a fixed field with no gantry inertia and the gantry drags the optical head
along every path, so their exposure and speed have no reason to agree.

**They also open at different numbers.** A panel's opening values are the
schema's defaults, then the form's control overrides, then the route's own —
`Post.default_overrides`, passed to `SettingsForm(route_defaults=…)`. The
gantry route declares none, because it is OLOS unchanged and comparable with
OLOS's output. `GalvoPost` declares eighteen: every speed that becomes an `F`
word on a scan path, and the powers beside them. Without that layer the galvo
panel inherited gantry feeds, which is not a slow setting but the wrong
process — see *What stops a sliced program running today*.

Route defaults are resolved **per control**, in `_Group._opens_at`, rather than
applied to the form afterwards. `apply()` builds a group in order to reach it,
so applying them would expand every section holding one at startup and undo
the lazy build the whole form is arranged around. `reset()` includes them, or
Reset on the galvo panel would hand it the gantry's speeds.

One inherited default is overridden in the form itself, for a different reason,
and only one. OLOS's layer height input declares `step="0.1"`, which gives one
decimal place — so the control could not express an LPBF layer at all: 0.05
became 0.1, and 0.075, the step in this machine's proven job files, became 0.1
as well. The form overrides the step and range and opens at
`params.LAYER_HEIGHT_MM_TYPICAL`. `params.py` keeps OLOS's 1 mm, so the engine
still reproduces OLOS exactly when asked to.

## Why the form shows 68 settings and not 220

OLOS has 185 exposed controls, and it never shows them all at once — its form
carries 95 `v-if` expressions. Solid mode and contour-plus-infill are
alternatives, not layers of the same thing. Engraving settings mean nothing
while vectoring. The second variable-grid band only exists once the first is
switched on. Showing everything regardless is what made this feel like too many
parameters.

`schema.Field.visible_when` is a predicate over the current values, translated
from those `v-if` expressions — including the four computed properties they rest
on (`isEngravingMode`, `firstZoneIsEngraving`, `intermediateZoneIsEngraving`,
`hasAnyEngravingLayers`). So the interface shows what OLOS would show for the
same settings:

| State | Settings on screen |
| --- | --- |
| Defaults | **68** |
| Solid Object on | **35** |
| Everything, ignoring relevance | 217 |

A further **32** are hidden outright, because OLOS's form never exposes them at
all — `surface_skin_*`, `internal_floor_support_*` and a few derived values. The
engine reads them and they ride on their defaults; there is no label, range or
upstream intent to inherit.

Extracting those conditions took three attempts, and the first two were wrong in
ways that would have hidden the wrong things:

- **A guard that rejected its own output.** String literals like `'engraving'`
  read as unknown identifiers, so 46 perfectly good conditions were discarded.
- **Indentation-based nesting.** A Vue tag's attributes are indented deeper than
  the tag, and self-closing tags have no `</…>`, so the stack both over- and
  under-popped — a `div`'s condition stayed in force over everything that
  followed it, and `<q-input v-if=… />` never popped at all. That gave
  `engraving_contour_thickness` the condition `intermediate_zone_enabled`, which
  is nonsense. It now scans tags, not lines, respecting quoted attributes.

Relevance is an interface concern only. Every key the engine reads is still in
the dict it is handed, hidden or not — `test_schema.py` asserts it.
