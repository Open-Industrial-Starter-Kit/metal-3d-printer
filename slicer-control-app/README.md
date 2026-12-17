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
| **Controls** | Jog pad (XY + Z + A reservoir + B recoater), step size and speed, per-axis homing (X/Y/Z/A/B), unlock, soft reset, work-zero buttons, Type coordinates (machine / job / galvo), Dry run, Facing, Frame. | `ui/pages/controls.py` |
| **Slicer** | Two slicers behind a mode switch: **Gantry** (the optics ride the gantry to every scan path) and **Galvo** (the gantry holds still and the mirrors scan). Open a model, set it up, slice, preview the scan paths, save or send. Settings and profiles are kept separate per route. | `ui/pages/cam.py`, `ui/slicer_panel.py`, `ui/slicer_form.py`, `slicer/` |
| **Live Preview** | 3-D view of the opened job's toolpath with live position; already-cut path in orange. | `ui/pages/live_preview.py` |
| **Console** | Raw TX/RX with the machine; send JSON or G-code by hand; save the log. **GRBL** toggles CPU-A passthrough, which raw lines (`$$`, `$114=6000`, G-code) need to reach grblHAL at all, and which is what echoes its replies back. | `ui/pages/console.py` |
| **App menu** | Controller UF2 reboot, machine info and job history, firmware debug toggles, graphics mode. | `ui/app_menu.py` |

## Connection

**USB serial if a board is plugged in, Ethernet if one is not.** The app picks the
transport itself unless told otherwise. CPU-B serves the same newline-delimited JSON
protocol on both, so nothing else in the app changes with it.

**USB serial.** The app probes serial ports with `{"type":"serialPing"}` at 2,000,000 baud
and connects to the one that answers **as CPU-B**. CPU-C has its own USB port for bring-up
and answers `serialPing` as well, so the probe skips any reply stamped `"from":"cpuc"` —
otherwise it adopts whichever board enumerated first and the whole UI reads empty.

**Ethernet.** If no serial board is found within a couple of seconds, the app broadcasts the
same `serialPing` on UDP 8889 and connects to the machine that answers, on TCP 8888. To skip
discovery and name the machine outright — a different subnet, or a broadcast the network
drops — set the address in the environment:

```bash
METALPRINTER_HOST=192.168.1.57 python main.py
```

**Which transport is in use is shown in two places.** In the right-hand status column, as a
`Link ETHERNET` / `Link USB` line directly under *Galvo* and *Fiber* (green for Ethernet,
with the address in its tooltip), and in the status bar as `Connected over Ethernet:
192.168.178.85:8888` or `Connected over USB: /dev/cu.usbmodem1401`. Worth checking rather
than assuming: serial wins whenever the link is re-established, so if the network link drops
for a moment while a USB cable happens to be plugged in, the app comes back on USB. That
looks identical to a working Ethernet session unless the status bar is read. The discovery
log says the same thing at connect time, prefixed `[Discovery]`.

Two things worth knowing about the Ethernet link:

- **The machine accepts one client at a time.** A second app is refused with
  `networkClientAlreadyConnected` and told so in the discovery log, rather than left with a
  socket that silently does nothing.
- **There is no authentication.** Anyone who can reach the machine on the network can
  command it. Keep it on a network where that is acceptable.

**To choose the transport there are two places.** On the searching splash, an
`Auto` / `USB` / `Ethernet` selector sits under the spinner — that is where you are when the
hunt is failing, which is usually when the choice matters. Once connected, click the `Link`
line in the right-hand column: it switches to the other one and
reconnects: from Ethernet to USB, from USB (or no link) to Ethernet. Both drive the same
`Connection.set_transport_preference()`, and the splash shows whichever is in force
whenever it reappears. The choice is a pin, not
a one-off — after a pin, a dropped link comes back on the same transport instead of falling
back, so a USB cable left plugged in for debugging no longer takes over an Ethernet session.
`METALPRINTER_TRANSPORT=ethernet` (or `usb`) pins it from the start; anything else means
`auto`.

Switching **drops the link and reconnects**, which is unavoidable: the firmware answers on
whichever socket asked, so a live session cannot be moved between them. Don't do it mid-job.

Serial is preferred when both are available, and the transport adopted at connect time is
kept for the session — a link coming up later does not take over mid-job. The policy
re-runs when the active link drops. There is still no WiFi, no WebSocket server and no BLE
discovery: CPU-B has no radio, so all of that was removed.

The *UF2 reboot touch* is USB-only, because there is no way to send a 1200-baud open over
TCP. On an Ethernet link `serial_port()` returns `None` and that path is simply unavailable;
use `transport_peer()` for something displayable either way.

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
the central `Connection` hub (`connection.py`), which owns an `AutoTransport`
(`auto_transport.py`). That in turn owns a `SerialWorker` (`serial_worker.py`) and a
`TcpWorker` (`tcp_worker.py`) and presents the surface of one transport, so nothing above
it branches on which link is live.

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

**The three laser and optics buttons all say "on/off"** — **Galvo power on/off**, **Fiber
laser power on/off**, **Diode laser on/off**. They sit in the move row under the jog pad and
they are switches, not labels: each one is checkable and the tick is the commanded state.
The captions were "Galvo power" and "Fiber laser", which read as names for the hardware
rather than controls for it.

**Diode laser on/off** sends bare `M3` and `M5` to CPU-A, as two raw G-code lines through
CPU-B's passthrough. The 24 V diode hangs off grblHAL's spindle output — X and Y carry it —
so it is the one laser here driven with plain G-code instead of through CPU-C.

There is no `S` word, by request, and that may be why no beam appears. CPU-A runs `$32=1`
(laser mode), where grblHAL gates the PWM on the modal motion mode: an `M3` issued outside a
G1/G2/G3 mode has its power forced to zero (`laser_disable` in grbl's `gcode.c`). CPU-B
independently turns an `M3` that has never seen an `S` into `M3 S0`. So if the diode stays
dark, the command is arriving and the power word is what is missing — either add an `S`
(`$30=100`, so `S` is percent) or set `$32=0`.

Nothing reports this state back, unlike the galvo and fiber buttons, so the tick is the only
record of it. It is cleared when the link drops, because grblHAL returns from a reset or a
reconnect with the spindle off and a ticked button would then be wrong.

**Fiber laser power** is a sequence, not a switch. The **Fiber laser power on/off** button
in Controls asks CPU-C to close the RFL-C200A's relays in the order it requires -- interlock, then main
power, then remote on -- and to open them in reverse coming down. The relays are
electromechanical (SRD/HK4100 class), so each step is an audible click, and with the default
settle times the three are spread over about six seconds. The right panel names the step in
progress for that reason: a label that only changed at the end would look like the button
had done nothing while the machine was clearly clicking.

It cannot make the laser emit. Every step forces the beam outputs safe first -- PWM setpoint
to zero, MOD+ gate low -- and it never touches `Laser_EN`, so the *enable* step that arms the
laser is deliberately not part of this sequence: that is the **Arm laser** button below. It is
refused while a job is running, while the laser is armed, and a second press mid-sequence is
refused as `busy`.

**Laser test** (Controls, under the Z and B columns) is a power slider, an **Arm laser**
latch, a hold-to-fire button and a **Red beam** toggle. All are disabled until the fiber
laser is powered.

**Arm laser is what lets a job fire at all.** Emission needs three things to agree -- this
arm (`Laser_EN`, DB25 18), the MOD+ gate and a non-zero setpoint -- and a running job drives
the last two itself, thousands of times a second, for as long as the build takes. No
dead-man holds for four hours, so the arm is a latch held by the operator: **arm before
pressing Start, disarm after**. Arming emits nothing by itself; the file still decides where
the light goes.

The button stays live whenever the machine reports it armed, even mid-job, so the disarm is
always reachable -- arming is gated, disarming never is. CPU-C refuses a *new* arm once a
scan is running, and clears the arm itself when the supply drops, when a program finishes or
errors, and on an aborted layer. The button follows the machine, not the last click.

> Until 2026-12-14 there was no such button, and `Laser_EN` was asserted only for the length
> of a hand-held **Laser test** burst. **Every job therefore ran unarmed** -- mirrors
> scanning, gate toggling, setpoint tracking `S`, and no light at all. A hand shot worked and
> a 131-layer cube produced nothing. If a program traces correctly and produces no part, read
> the arm first.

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

**X, Z, A and B jog inverted; Y does not. Z, A and B start at 1 mm.** The arrow that reads
as "up" (or "right" for B) sends the *negative* machine direction on X, Z, A and B. Y is the
one left at `+1`, and that is a correction rather than an exception: it was inverted here
while CPU-A ran `$3=2`, which inverted Y at the driver, and the settings write of 2026-12-11
set `$3=0`. Losing the driver's inversion reversed the pad, so the sign here went back with
it. The diagonals read the same two signs as the cardinals beside them, so a 45° arrow
cannot disagree with the arrow next to it.

Z, A and B also preselect **1 mm** of step where X and Y use 10 mm: these three carry the
bed, the reservoir piston and the recoater, and a mistaken tap at 10 mm there is a layer
height out rather than a nudge.

This is a button-to-sign mapping only — `_X`, `_Y`, `_Z`, `_A` and `_B` in `controls.py`,
each flippable on its own. It is **not** an axis direction change: a program's own moves
are unaffected and the position read-out still counts in machine direction. An axis running
the wrong way during a *job* is grbl's `$3` invert mask on CPU-A, not this.

**The A axis** also shows its position in the right panel permanently — it used to appear
only in Rotary Mode.

**The galvo field position** sits straight under the stage axes as **GX** and **GY**, with
no heading of its own — the `G` prefix already says what they are. They are mm of scan
field, come from CPU-C rather than grbl, and have no work zero and no zero button, which is
why they are not simply two more axis rows.

**Typing a galvo coordinate is limited to 90–170 mm on both GX and GY**, in *Type
coordinates → Galvo*. Outside that the **Park** button stays grey and nothing is sent; the
note under the fields states the range, so a dead button is never a mystery. The scan field
is 250 mm square and CPU-C would accept any point in it, but the bed sits inside this
narrower window: it keeps a typed coordinate over the part of the field that is actually
useful, and away from the field edge, where a square corner asks the mirrors for more
deflection than a circular lens field can pass. The limit is `GALVO_LIMIT_MM` in
`connection.py`.

This guard covers **typing only**. A sliced job is not checked against it — those
coordinates come from the slicer's own bed mapping — and CPU-C itself still refuses only
what falls outside the full 0–250 mm field.

**Chamber oxygen** follows them, as **O₂ … %**. It is CPU-B's own sensor (a DFRobot SEN0465
on its I2C1 header), polled every 5 s over the JSON API — an electrochemical cell responds
in tens of seconds, so there is nothing to gain from asking faster. It reads `--.--` until a
reading arrives, and goes back to `--.--` if the sensor stops answering: **dashes are not
zero**. On a machine whose chamber has to stay inert, 0.00 % is a real and meaningful
reading, so it must never be what "no sensor" looks like, and a stale number left sitting
there would be worse than none.

**Three read-outs sit at the foot of the right panel, from three different sources**, which
is why each carries a tooltip naming its own. **Feed Rate** is the *gantry's* alone: grbl's
number, reported by CPU-A through CPU-B. It says nothing about the mirrors — CPU-C has its
own scan speed, set per block and not polled — so a galvo-only job leaves it at zero while
the machine is working.

**Diode Laser** is grbl's spindle report. On this machine that output drives the diode, and
with `$30=100` the number is already a percentage, so nothing is converted on the way. It is
also already scaled by the spindle override.

**Fiber Laser** is CPU-C's own setpoint, from `laserPower` in its `getStatus` (see
`../firmware/CPU-C/README.md`). It is **dimmed while the beam gate is shut**, which is the
normal state between marks: a rapid inside a scan closes the gate and leaves the setpoint
alone, so an undimmed figure would claim a beam in every gap. Neither power is a
measurement — both are read-backs of what was commanded. The RFL-C200A's power monitor is
not wired to the board.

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

**The two routes also open at different numbers.** The Gantry panel opens at
OLOS's own defaults, unchanged. The Galvo panel opens at galvo speeds — 400 to
800 mm/s against the gantry's 33 to 50 — because the mirrors and the gantry
have nothing in common on this point, and CPU-C obeys an `F` word literally.
Every one of those is an ordinary control you can change, and **Reset** returns
each panel to its own route's values, not the other's. They are a starting
point taken from the published 316L window for a ~200 W fiber source; nothing
in them is calibrated on this machine.

**Every layer gets the powder routine, the first one included.** The routine is
reservoir lift, bed step, recoater sweep out and back, and it now runs before
layer 0 as well as between layers, so a job never scans before powder has been
spread. Upstream OLOS skipped it before the first layer, which assumed the
operator had laid that layer by hand. Set **No-Routine First Layers** to N to
skip it for the first N layers deliberately -- the knob for re-exposing a first
layer for adhesion -- and leave it at 0 to routine every layer.

**The machine coordinates in Machine Routine are this controller's**, re-measured
on Control Board V2 on 2026-12-11: parking X/Y, recoater throw and recoater home.
The values inherited from the previous controller put the park at X-395.5, which
is outside this machine's travel, so the first line of a galvo job drove X into
its limit before anything was scanned. Bed offset X/Y are *not* yet re-measured
and are still the inherited pair.

**The laser is armed by hand.** A sliced program carries the geometry, the
exposure and the recoat, and no arming step for either laser. A job traces its
whole path with emission enable deasserted, so powering and arming the head
stay deliberate operator actions. That is by choice, not an omission.

**Slice floats in the bottom-left of the 3D view**, with its progress bar and
status line, so the view runs to the bottom of the window instead of stopping
short for a footer. It sits under the tool strip, at the far end of the same
left edge; the axis gizmo was moved to the bottom-right to clear the corner,
because a button over the gizmo would cover the one thing in the view that says
which way up the part is. It stays on the Toolpath view too — re-slicing after a
settings change is done while looking at the paths the last slice produced.

**Save… and Send to Machine sit under the settings column**, stretched to fill
its width between them. They export what the form describes; across the full
page width they also sat under the 3D view, which they have nothing to do with.

Slice has **no panel behind it** — the button is a card already, and a second
one just drew a white box on the viewport. That puts the status line and the
progress bar straight onto the near-black view, so both take colours that read
there rather than the page's own.

The floating controls are placed by absolute geometry, so nothing re-fits them
when their own contents change size. `_ViewOverlay` watches its children for
`LayoutRequest` and re-anchors on it: the Slice card grows leftward out of its
corner when a status line appears rather than clipping or drifting off it.

### Scale, mirror and rotate

A vertical **icon strip** floats inside the 3D view at its top-left — scale,
rotate, mirror, then undo, redo and reset.

The first three are **toggles that open a panel** beside the button that opened
it: a scale percentage per axis (**uniform** on by default, so one number drives
all three), rotation in degrees about each axis, or **mirror** toggles for X, Y
and Z. Pressing the open tool again shuts it, and the view opens with nothing
over it but the strip. Leaving for the Toolpath view and coming back does not
re-open a panel that was shut.

The panel hugs whichever tool is open. Worth saying because a `QStackedWidget`
hints the largest of all its pages, so Mirror's three small buttons came out in
a box as wide as Scale's three spin boxes until only the current page was
allowed to carry a size.

Strip and panel float *over* the viewport rather than sitting above it, the way
OLOS does it: the model view is the one thing on this page that wants every pixel, and a
strip plus a control row stacked above it took a fifth of the height. They are
ordinary child widgets placed by `_ViewOverlay`, so they take their own clicks
and everything else falls through and orbits the model. That works only because
neither canvas is a `QOpenGLWidget` — both render offscreen and blit with
`QPainter`, so a child composites over them normally.

They are shown on the **Model** view only: they act on the model, not on the
sliced toolpath.

**Changing a transform does not move the camera.** Scaling changes the model's
bounding diagonal, which is what the view re-frames itself from, so every nudge
of a spin box used to throw the part back to the home angle mid-edit. The
re-draw now passes `keep_view` (the same flag the layer-range slider uses on the
toolpath canvas), holding yaw, pitch and pan exactly and clamping only the zoom
distance into the range the new size implies. Opening a *different* model still
re-frames, because a camera set for the last part says nothing about this one.

**Undo and redo** walk the transform history. A restore writes all six controls
at once and records nothing, so one press steps back one *action* rather than
one spin-box.

The strip is modelled on OLOS's but is not a copy of it. OLOS also offers move,
lay flat, centre, duplicate and delete, which belong to a scene of several
objects placed on a bed; this slicer bakes exactly one mesh and hands the engine
a footprint beside it, so those tools have nothing to act on and are left out
rather than drawn greyed out.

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

### The X/Y/Z indicator

Both 3D views draw a small orientation gizmo in the bottom-right corner: three
coloured balls on arms, with a faint dot marking each negative direction so the
axis is still readable when it points straight at the camera. It had the
bottom-left corner until Slice was moved there.

**This machine is Z-up**, so the blue Z ball is the one pointing at the ceiling.
OLOS shows green on top because OLOS is Y-up; the colours here are the usual CAD
ones (X red, Y green, Z blue) and only the arrangement differs. An indicator that
disagreed with the model under it would be worse than none.

It is drawn with `QPainter` over the blitted GL frame — see
[`ui/pages/axis_gizmo.py`](ui/pages/axis_gizmo.py) — so it costs no second
context, and it works on the toolpath view's software fallback too. It is
decoration, not a control: clicking it does nothing.

The slicing engine is OLOS's, vendored and adapted;
[`slicer/README.md`](slicer/README.md) covers what it is, what had to change,
and what is still unverified.

**A part has been printed with it.** In December 2026 the galvo route sliced a
test cube and the machine built it - powder routine, scan, recoat, layer after
layer, with the fiber laser armed by hand. It is the first part printed from
this app, and the first from the fiber configuration.

Nothing refuses a sliced program on either side any more. The two blockers this
section used to list are closed: CPU-B's soft limits were Piccola's envelope and
rejected OLOS's bed reference *silently* during a job, and the build piston's
direction convention was unsettled. What replaced them is written up in
`slicer/README.md` - soft limits gated off on both sides until this machine's
envelope is measured, and the piston's step confirmed positive, OLOS's
convention rather than the inherited envelope's sign.

What is left is calibration, not a blocker. Bed offset X/Y are still the
inherited pair, the scan field map is still nominal, and the galvo panel's
speeds and powers are a published starting point rather than a parameter set
measured here. The cube shows the path from model to built part works end to
end; it does not qualify the numbers that path carried.
