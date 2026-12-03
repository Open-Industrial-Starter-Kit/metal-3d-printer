# OISK Metal 3D Printer — Slicer and Control App

Cross-platform (macOS / Windows / Linux) desktop app for the OISK Metal 3D Printer,
built with **PySide6 (Qt)**. It talks to **CPU-B** over USB serial using the JSON
protocol documented in [`../firmware/CPU-B/README.md`](../firmware/CPU-B/README.md),
and reaches **CPU-C** (galvo and laser) through CPU-B's `"target":"cpuc"`
passthrough — see [`../firmware/CPU-C/README.md`](../firmware/CPU-C/README.md).

> **Where this came from.** This started on 2026-11-27 as a copy of the Piccola CNC
> desktop CAM app, which controls a 3-axis milling machine over the same shape of JSON
> protocol. The machine-control half transferred; the milling half did not. What has
> been removed since, and what is still inherited and still wrong for this machine, is
> at the bottom of this file. The original 56 KB Piccola README is in git history at the
> commit that added this directory.

## Pages

| Page | What it does | Code |
|---|---|---|
| **Files** | Jobs on CPU-B's SD card: search, sort, upload, download, rename, delete. Uploads go out as `startFileTransfer` + `fcl` chunks. | `ui/pages/file_manager.py` |
| **Controls** | Jog pad (XY + Z), step size and speed, homing, unlock, soft reset, work-zero buttons, Go to XY₀, Type coordinates, Dry run, Facing, Frame. | `ui/pages/controls.py` |
| **Slicer** | Two slicers behind a mode switch: **Gantry** (the optics ride the gantry to every scan path) and **Galvo** (the gantry holds still and the mirrors scan). Open a model, set it up, slice, preview the scan paths, save or send. Settings and profiles are kept separate per route. | `ui/pages/cam.py`, `ui/slicer_panel.py`, `ui/slicer_form.py`, `slicer/` |
| **Live Preview** | 3-D view of the opened job's toolpath with live position; already-cut path in orange. | `ui/pages/live_preview.py` |
| **Console** | Raw TX/RX with the machine; send JSON or G-code by hand; save the log. **GRBL** toggles CPU-A passthrough, which raw lines (`$$`, `$114=6000`, G-code) need to reach grblHAL at all, and which is what echoes its replies back. | `ui/pages/console.py` |
| **App menu** | Machine name, hardware settings, machine info and job history, firmware debug toggles, graphics mode. | `ui/app_menu.py` |

## Connection

**USB serial only.** The app probes serial ports with `{"type":"serialPing"}` at
2,000,000 baud and connects to the one that answers **as CPU-B**. CPU-C has its own
USB port for bring-up and answers `serialPing` as well, so the probe skips any reply
stamped `"from":"cpuc"` — otherwise it adopts whichever board enumerated first and the
whole UI reads empty. There is no WiFi, no WebSocket server
and no BLE discovery: CPU-B has no WiFi, so all of that was removed.

A **developer offline mode** (*Develop offline* on the search screen) simulates a
connected idle machine so the UI can be exercised with no hardware. It is the only other
way a "link" is reported up — see `is_offline_link` / `link_changed` in `connection.py`.

## Setup

```bash
python3 -m venv venv && source venv/bin/activate    # (Windows: venv\Scripts\activate)
pip install -r requirements.txt
python main.py
```

Open3D is optional and only powers surface reconstruction in the `.ply` viewer; the app
runs without it.

## Layout

`main.py` boots the Qt app; `main_window.py` assembles the shell (top bar, side menu,
page stack, right panel, bottom bar). Pages live in `ui/pages/`. Every panel is wired to
the central `Connection` hub (`connection.py`), which owns the `SerialWorker`.

## Packaging

`piccola-cnc.spec` builds a **one-folder** bundle, not a single `.exe` — QtWebEngine's
helper process and resource files do not survive one-file packing. Ship the whole folder.
See `build_windows.bat`, `build_unix.sh`, `build_linux.sh`.

## What was removed, and what is still inherited

Each removal was its own commit, so `git log -- slicer-control-app` shows what went and
why, and any one can be read back in isolation.

- **The CAM subsystem.** Kiri:Moto and EasyTrace5000 generate *milling* toolpaths, so
  none of that work transferred to laser scan paths. What did transfer is the export
  hand-off: `gcode_exported` still feeds the upload queue in `main_window.py`, and
  `export_root` is still where a program is staged before the machine takes it. The page
  itself is now the slicer — see `slicer/README.md`.
- **The laser distance sensor**, which this machine does not have — with the flows that
  existed only to consume it: edge finding, centre detection, height map, 3D scanning,
  and the laser-zero move.
- **Spindle control**, which this machine does not have — including the pre-start check
  that stopped the spindle before a job.
- **WiFi**, in full.
- **The homing lock** — the overlay that blocked the whole window on connect until the
  machine had homed. Homing is still available from the Controls toolbar; it is no longer
  compulsory, which matters because this machine's homing is not configured yet.
- **Tool-length probing** (the toolbar read-out, its flow, the Probe Reference Z setting and
  the `getToolLength` poll CPU-B was refusing anyway).
- **Detect Z₀** and its flow, and the now-empty *Sensor detection* group it sat in.
- **Bed to front.**
- **Rotary Mode in full** — the toolbar toggle, the setup flow, the A-axis step row, Stock
  length, Go to X₀, the A-zero upload fix, the ROTARY chip, and the rotary gating that ran
  through most of the Controls page.

**Still inherited and still wrong for this machine:** Facing, which generates a milling
raster and still emits `M3`/`S`/`M5` into it — left whole because half-editing it would
produce wrong G-code rather than no G-code. Rotary *G-code parsing* also survives in the
preview and job summary (`ui/pages/live_preview.py`, `ui/job_summary.py`): it reads a rotary
header and wraps a toolpath onto a bar. That is dormant file-format handling, not control,
and unpicking it would mean refactoring a working 3-D renderer for no gain.

**Fiber laser power** is a sequence, not a switch. The **Fiber laser** button in Controls
asks CPU-C to close the RFL-C200A's relays in the order it requires -- interlock, then main
power, then remote on -- and to open them in reverse coming down. The relays are
electromechanical (SRD/HK4100 class), so each step is an audible click, and with the default
settle times the three are spread over about six seconds. The right panel names the step in
progress for that reason: a label that only changed at the end would look like the button
had done nothing while the machine was clearly clicking.

It cannot make the laser emit. Every step forces the beam outputs safe first -- PWM setpoint
to zero, MOD+ gate low -- and `Laser_EN` is not driven at all, so the *enable* step that
would arm the laser is deliberately not part of this sequence. It is refused while a job is
running, and a second press mid-sequence is refused as `busy`.

**Laser test** (Controls, under the Z and B columns) is a power slider and a hold-to-fire
button, plus a **Red beam** toggle. Both are disabled until the fiber laser is powered.

The slider runs **10-100%** of 200 W, not 0-100: the RFL-C200A's own range is 20-200 W, so
below 10% the setpoint is out of spec. CPU-C refuses out-of-range values as well -- the
limit is in both places deliberately.

**Laser test emits while held and only while held.** It is not checkable, because there is
no "on" state that could be left latched. Holding it sends a refresh every 100 ms and
CPU-C drops the beam if one is more than 400 ms late, so a frozen UI, a closed lid or a
pulled cable stops the laser without anything having to be delivered. Releasing sends an
immediate stop as well, but that is the fast path, not the safety mechanism. See
`_HoldFire` in `ui/pages/controls.py`.

**Red beam** is the safe one: 0.1-1 mW of visible red, nothing armed, a plain toggle. Use
it first -- it proves the whole GPIO -> DB25 control chain and its polarity with no
infrared anywhere.

**A and B now have jog controls**, laid out to match the machine rather than the alphabet.
**A** is the powder reservoir piston, so it is a vertical column beside Z and shares the Z
step-size and speed selectors. **B** is the recoater blade, which travels across the bed, so
it is a horizontal row under the XY pad and has a step row of its own. Both are **tap-only**:
the firmware has no continuous jog for either, so holding does not start one. They send
`moveA` and `moveB` — `moveB` works but is undocumented in CPU-B's README.

**The A axis** also shows its position in the right panel permanently — it used to appear
only in Rotary Mode.

**Not yet connected to this machine at all:** nothing here knows about layers, the galvo,
the recoater or CPU-C. Driving a build means using CPU-B's `sendFileToCPUC` and CPU-C's
layer API, neither of which this app calls yet.

## The Slicer

Two routes to the same machine, behind the mode switch at the top of the page.

| Route | What it does | When it is right |
|---|---|---|
| **Gantry** | Leaves the program as a stage file. The optics ride the gantry to every scan path, the way OLOS does it. | Parts larger than the galvo field. |
| **Galvo** | Splits it into `M610`/`M611`/`M600` blocks, so the gantry only recoats and the mirrors scan. | What the machine is built to do. The part must fit the field. |

The settings form shows only what applies: 68 of 220 at the defaults, 35 with
Solid Object on, because solid mode and contour-plus-infill are alternatives and
the engraving settings mean nothing while vectoring. A search box finds a setting
by name across collapsed sections, and the header says how many apply.

Open a model (STL, 3MF, OBJ or AMF), adjust the settings, press **Slice**, look
at the scan paths in the Toolpath view, and then **Save…** or **Send to
Machine**. Sending hands the program to the same upload queue the Facing program
uses. Each route keeps its own settings and its own named profiles.

### Scale, mirror and rotate

Above the 3D view: a scale percentage per axis (**uniform** on by default, so one
number drives all three), **mirror** toggles for X, Y and Z, rotation in degrees
about each axis, and **Reset**.

Everything follows immediately — the model in the view, the size and layer count
on the model line, and the bed-fit check, which matters because scaling a part up
is the easiest way to push it off the bed and being told at the **Slice** instead
of at the scale wastes the slice. The transform is also shown in words on the
model line (`scale 200%, mirror Y`) so one left on by accident cannot hide behind
an unchanged file name.

Scale is a percentage rather than a target size in millimetres because the engine
is handed a footprint separately from the file and the two must not disagree; see
[`slicer/transform.py`](slicer/transform.py).

**STL only.** 3MF, OBJ and AMF are measured by PrusaSlicer and arrive without
triangles, so there is nothing to transform and nothing to draw — the bar
disables itself and says so. Those formats have no 3D preview either.

A transform does not survive opening another model: the number would still be on
screen, chosen for a part that is no longer there.

What reaches the slicer is a **baked STL**, written beside the output as
`.<name>.transformed.<digest>.stl` and deleted when the slice ends, even if it
fails. That is why the mirror works at all: PrusaSlicer's CLI has no mirror flag.
A transform that would leave the part with no footprint at all is refused rather
than sliced.

The slicing engine is OLOS's, vendored and adapted;
[`slicer/README.md`](slicer/README.md) covers what it is, what had to change,
and what is still unverified.

**Nothing has been printed with it yet.** Two things stop a sliced program
running, both reported in the panel before anything is exported, and both
decisions about the machine rather than about the slicer: CPU-B's soft limits
are still the Piccola envelope and reject OLOS's bed reference *silently* during
a job, and the build piston's direction convention is unsettled. Both are
written up in `slicer/README.md`.
