"""
slicer/post.py
Turning the engine's output into a job this machine will actually run.

The engine emits one stream of single-coordinate-system GRBL, because OLOS
scans with its gantry. This machine has two XY systems, so there are two ways to
take that output, and this module is both of them behind one interface:

* :class:`GantryPost` -- leave it as it is. CPU-B's dialect says "a file with no
  marker at all is a stage file" (firmware/CPU-B/README.md 5.13.2.1), and
  OLOS's output *is* a stage file, so the gantry route needs no translation at
  all. What it needs is checking.
* :class:`GalvoPost` -- split it into ``M610``/``M611``/``M600`` blocks through
  ``retarget.py``, so the mirrors scan and the gantry only recoats.

Both return a :class:`PostResult`: the program, and a list of notes the
interface shows. The notes are the point of this module.

**The soft limits no longer refuse anything, on either side.** They used to be
the headline here: CPU-B shipped Piccola's envelope -- X 0..143, Y -145..0,
Z -70..0 -- and OLOS's bed reference, ``G53 X-238.5 Y-158.0``, is outside it, so
``evaluateAndApplySoftLimitsForOutgoingLine`` returned false and the job path
called ``stopJobWithReset()`` **without sending the app any error**: the machine
stopped at line two of the program and nothing said why. That is fixed in the
firmware -- ``SOFT_LIMITS_ENABLED false`` in ``Config.h`` gates
``isWithinSoftLimitRange()``, the jog-to-limit and the upload bounds check --
and ``SOFT_LIMITS_ENFORCED`` below follows it, so this module reports extremes
and refuses nothing. The machinery stays on both sides for when this machine's
envelope is actually measured; the hard limit switches are the backstop
meanwhile. The old failure is kept on the record because it was invisible.

**The gantry route cannot fire the laser.** The laser gate and its power PWM are
CPU-C pins (GP20 and GP21), driven by CPU-C's own ``M3``/``M5``/``S`` parser. In
a stage block ``M3 S500`` goes to CPU-A, which is not wired to the fiber laser.
So a gantry job today traces every path correctly with the beam off. That is
worth knowing before loading powder.
"""

import re

from . import retarget


# ──────────────────────────────────────────────────────────────────────────────
# The machine envelope
# ──────────────────────────────────────────────────────────────────────────────
#
# This check exists to predict what the firmware will actually do, so it tracks
# firmware/CPU-B/src/Config.h rather than describing an ideal machine.
#
# CPU-B no longer enforces soft limits: SOFT_LIMITS_ENABLED is false there,
# because every value it shipped with was *Piccola's* -- a 143 x 145 x 70 mm
# mill -- and this printer is roughly X 400, Y 200, Z 92 in negative machine
# coordinates. Enforcing them refused every real program at its bed reference,
# silently. So the mirror below follows: with nothing enforced there is no
# envelope to measure against, and reporting one would be inventing a limit the
# machine does not have.
#
# The numbers are kept for when this machine's envelope is measured. Set
# SOFT_LIMITS_ENFORCED back to True in the same change that corrects both these
# values and Config.h -- they have to agree, or the app and the machine
# disagree about what will run.

SOFT_LIMITS_ENFORCED = False

DEFAULT_ENVELOPE = {
    "min_x": 0.0, "max_x": 143.0,
    "min_y": -145.0, "max_y": 0.0,
    "min_z": -70.0, "max_z": 0.0,
}

_WORD = re.compile(r"([A-Za-z])\s*(-?\d*\.?\d+)")


class Note:
    """One thing to tell the operator. Severity is 'info', 'warn' or 'fail'."""

    __slots__ = ("severity", "text")

    def __init__(self, severity, text):
        self.severity = severity
        self.text = text

    def __repr__(self):
        return f"Note({self.severity!r}, {self.text!r})"

    def __eq__(self, other):
        return (isinstance(other, Note)
                and (self.severity, self.text) == (other.severity, other.text))


class PostResult:
    """A finished program, plus what should be said about it."""

    def __init__(self, text, notes=None, stats=None):
        self.text = text
        self.notes = list(notes or ())
        self.stats = dict(stats or {})

    @property
    def ok(self):
        """False if anything would stop this program running."""
        return not any(n.severity == "fail" for n in self.notes)

    @property
    def failures(self):
        return [n for n in self.notes if n.severity == "fail"]

    @property
    def warnings(self):
        return [n for n in self.notes if n.severity == "warn"]


# ──────────────────────────────────────────────────────────────────────────────
# Resolving coordinates the way the firmware does
# ──────────────────────────────────────────────────────────────────────────────

class _Resolver:
    """Tracks machine position and work offset through a program.

    Mirrors ``evaluateAndApplySoftLimitsForOutgoingLine``: ``G53`` addresses
    machine coordinates directly, anything else is work coordinates plus the
    work offset.

    The firmware takes that offset from grblHAL's live ``WCO:`` report rather
    than tracking ``G92`` itself, so a perfect prediction would need the
    machine's state at the moment the job starts. It is predictable anyway,
    because an OLOS program sets its own origin in its first two instructions:
    ``G53`` to the bed reference, then ``G92 X0 Y0`` to call that zero. Simulate
    those two and every later coordinate resolves.
    """

    def __init__(self):
        self.machine = {"X": 0.0, "Y": 0.0, "Z": 0.0, "A": 0.0, "B": 0.0}
        self.wco = {"X": 0.0, "Y": 0.0, "Z": 0.0, "A": 0.0, "B": 0.0}
        self.absolute = True

    def feed(self, line):
        """Apply one line. Returns the machine-coordinate target it commands,
        as a dict of the axes it moves, or ``None`` for a non-motion line."""
        bare = line.split(";", 1)[0].split("(", 1)[0].strip()
        if not bare:
            return None
        up = bare.upper()
        words = dict((m.group(1).upper(), float(m.group(2)))
                     for m in _WORD.finditer(bare))

        if "G90" in up:
            self.absolute = True
        if "G91" in up:
            self.absolute = False

        axes = {k: v for k, v in words.items() if k in self.machine}
        if not axes:
            return None

        if "G92" in up:
            # G92 renames the current position, it does not move. The offset is
            # whatever makes the current machine position read the given value.
            for ax, val in axes.items():
                self.wco[ax] = self.machine[ax] - val
            return None

        if "G53" in up:
            target = dict(axes)
        elif self.absolute:
            target = {ax: val + self.wco[ax] for ax, val in axes.items()}
        else:
            target = {ax: self.machine[ax] + val for ax, val in axes.items()}

        self.machine.update(target)
        return target


def machine_extremes(gcode, skip_galvo_blocks=False):
    """The machine-coordinate range a program demands, per axis.

    ``skip_galvo_blocks`` honours what CPU-B does with a routed file: "Uploads
    measure stage blocks only... their coordinates are scan-field millimetres,
    and a 170 mm field position would otherwise fail a 143 mm machine
    envelope." So for a galvo program only the ``M610`` blocks are measured.
    """
    r = _Resolver()
    spans = {}
    in_galvo = False
    for line in gcode.splitlines():
        t = line.strip()
        if t == retarget.GALVO_MARKER:
            in_galvo = True
            continue
        if t == retarget.STAGE_MARKER:
            in_galvo = False
            continue
        if t.startswith(retarget.LAYER_BREAK):
            in_galvo = False
            continue
        if skip_galvo_blocks and in_galvo:
            continue
        target = r.feed(line)
        if not target:
            continue
        for ax, val in target.items():
            lo, hi = spans.get(ax, (val, val))
            spans[ax] = (min(lo, val), max(hi, val))
    return spans


def check_envelope(gcode, envelope=None, skip_galvo_blocks=False):
    """Notes about whether this program stays inside the machine envelope.

    Only X, Y and Z are checked, because those are the three the firmware
    checks. A and B -- the powder reservoir and the recoater blade -- are not in
    ``isWithinSoftLimitRange`` at all, so their extremes are reported for the
    operator and never refused.
    """
    # An explicit envelope is always honoured -- that is how a caller asks
    # "would this fit *these* limits?", and how this is tested. Without one,
    # there is an envelope to check only while the firmware enforces its own.
    env = None
    if envelope is not None or SOFT_LIMITS_ENFORCED:
        env = dict(DEFAULT_ENVELOPE)
        env.update(envelope or {})

    spans = machine_extremes(gcode, skip_galvo_blocks=skip_galvo_blocks)
    notes = []

    for ax in ("X", "Y", "Z") if env else ():
        if ax not in spans:
            continue
        lo, hi = spans[ax]
        emin = env[f"min_{ax.lower()}"]
        emax = env[f"max_{ax.lower()}"]
        if lo < emin - 1e-6 or hi > emax + 1e-6:
            notes.append(Note("fail",
                f"{ax} reaches {lo:.1f}..{hi:.1f} mm in machine coordinates, "
                f"and CPU-B's soft limits allow {emin:.1f}..{emax:.1f}. The "
                f"firmware checks G53 moves too, so this program stops at the "
                f"first offending line -- and on the job path it stops by "
                f"resetting, without sending the app any error. Either widen "
                f"SOFT_LIMIT_*_{ax}_MM in firmware/CPU-B/src/Config.h to match "
                f"this machine, or move the bed reference and parking position "
                f"in the Machine Routine settings."))

    # The piston's direction: SETTLED, 2026-12-07, and kept reported because
    # the total travel is still worth seeing before a long job.
    #
    # OLOS steps the build piston with "G1 Z<layer_height>" after "G92 Z0", so
    # it climbs by one layer height per layer. That used to be stated here as an
    # open question, because CPU-B's inherited envelope ran Z -70..0 -- zero at
    # the top, down negative -- and if that were right for this machine OLOS's
    # step would drive the piston *up* into the recoater blade. It was
    # deliberately not inverted on an assumption.
    #
    # The machine's own hand-written routine answers it: it steps "G1 Z0.05 F50"
    # after "G92 Z0", positive, and it has been run. So OLOS's convention is
    # this machine's convention, the inherited envelope's sign was Piccola's,
    # and nothing needs inverting. See the header in
    # slicer/olos/slicers_shared_methods.py for the full routine.
    if "Z" in spans:
        zlo, zhi = spans["Z"]
        if zhi > 1e-6:
            notes.append(Note("info",
                f"The build piston steps towards +Z, reaching {zhi:.2f} mm over "
                f"the job. That is the right direction: this machine's own "
                f"proven routine steps +Z after G92 Z0, the same convention "
                f"OLOS uses, so the platform descends as the part grows."))

    for ax in ("A", "B"):
        if ax in spans:
            lo, hi = spans[ax]
            notes.append(Note("info",
                f"{ax} travels {lo:.2f}..{hi:.2f} mm "
                f"({'powder reservoir' if ax == 'A' else 'recoater blade'}). "
                f"Not soft-limit checked by the firmware."))
    return notes, spans


# ──────────────────────────────────────────────────────────────────────────────
# The two routes
# ──────────────────────────────────────────────────────────────────────────────

class Post:
    """What a slicer panel needs from a post-processor."""

    #: Shown on the panel's tab.
    name = "?"
    #: One line, shown under the name.
    description = ""
    #: Appended to an exported filename, before the extension.
    suffix = ""
    #: Whether this route's stage blocks may command X and Y. Chooses which
    #: recoat routine the engine emits; see generate_routine_block.
    stage_moves_xy = True
    #: Settings this route *starts* the operator at, overriding the schema's.
    #: Not fixed values -- every one of them is an ordinary control the operator
    #: can change. See GalvoPost for why a route needs its own.
    default_overrides = {}

    def process(self, gcode, settings=None, envelope=None):
        raise NotImplementedError


class GantryPost(Post):
    """The engine's output, unchanged, as a stage job for CPU-A.

    There is deliberately no translation. CPU-B treats an unmarked file as a
    stage file, and the engine already emits exactly that: one coordinate
    system, the gantry's. Adding ``M610`` around it would be legal and would
    change nothing, so it is not added -- the file stays byte-identical to what
    the engine produced, which makes it comparable with OLOS's own output.
    """

    name = "Gantry"
    description = ("The optics ride the gantry to every scan path, the way OLOS "
                   "does it. No field limit, so the part can be as large as the "
                   "bed.")
    suffix = "gantry"

    def process(self, gcode, settings=None, envelope=None):
        notes, spans = check_envelope(gcode, envelope)
        stats = {"machine_spans": spans,
                 "lines": sum(1 for _ in gcode.splitlines())}

        # The finding that matters most about this route.
        notes.insert(0, Note("warn",
            "The laser will not fire on this route. Its gate and power are "
            "CPU-C pins, driven by CPU-C's own M3/M5/S parsing; in a stage "
            "block those commands go to CPU-A, which is not wired to the fiber "
            "laser. The gantry will trace every path correctly with the beam "
            "off. Useful for a dry run, not for a part."))

        if "X" in spans and "Y" in spans:
            (xlo, xhi), (ylo, yhi) = spans["X"], spans["Y"]
            notes.append(Note("info",
                f"Gantry travel: X {xlo:.1f}..{xhi:.1f}, Y {ylo:.1f}..{yhi:.1f} mm "
                f"in machine coordinates."))
        return PostResult(gcode, notes, stats)


class GalvoPost(Post):
    """The engine's output split so the mirrors scan and the gantry recoats."""

    name = "Galvo"
    description = ("The gantry holds still and the mirrors scan, which is what "
                   "the machine is built to do. The part must fit the galvo "
                   "field.")
    suffix = "galvo"
    # The gantry holds still, so its routine moves only the reservoir, the
    # build piston and the recoater.
    stage_moves_xy = False

    # ── Why this route needs its own exposure defaults ──────────────────────
    #
    # Every speed OLOS ships is a GANTRY speed, because OLOS scans with its
    # gantry: 2000-3000 mm/min, which is 33-50 mm/s. Taken unchanged onto this
    # route they are not merely slow, they are the wrong process. Measured on a
    # real slice before this existed, a 20x20x5 mm box came out carrying nothing
    # but F2000 and F3000 -- and CPU-C runs an F word faithfully, so the mirrors
    # would have marked at 50 mm/s.
    #
    # Two things are wrong with that. The galvo is good for 30,000 mm/s, so the
    # job takes 20-40x longer than it needs to. Worse, at S50 -- 100 W of a
    # 200 W head -- 50 mm/s is about 2 J/mm of linear energy against the
    # 0.2-0.3 J/mm an LPBF parameter set for 316L runs at: an order of
    # magnitude too much, deposited into a melt pool that dwells nine times
    # longer. That keyholes and spatters rather than printing.
    #
    # The numbers below are a STARTING POINT from the published 316L window for
    # a ~200 W fiber source (roughly 700-1200 mm/s at 0.08-0.12 mm hatch and
    # 60-120 J/mm3), not values measured on this machine. They are defaults
    # precisely so they can be changed: nothing here is calibrated, and the
    # first real prints are what will set them. What they guarantee is that the
    # galvo panel does not open holding the diode's gantry speeds.
    #
    # Speeds are mm/min, because that is what a G-code F word is. 48000 mm/min
    # is 800 mm/s.
    default_overrides = {
        # Bulk infill and the walls around it.
        "infill_speed": 48000,              # 800 mm/s
        "contour_speed": 36000,             # 600 mm/s, slower for edge definition
        "infill_power": 70,                 # % -> 140 W of 200 W
        "contour_power": 60,                # % -> 120 W

        # First layers fuse to the plate rather than to powder: more energy,
        # less speed, which is the usual compensation.
        "first_infill_speed": 30000,        # 500 mm/s
        "first_contour_speed": 24000,       # 400 mm/s
        "first_infill_power": 75,
        "first_contour_power": 70,

        # The transition band between the two.
        "intermediate_infill_speed": 42000,
        "intermediate_contour_speed": 30000,

        # Roof/skin passes, which are hatches like the infill and so take the
        # infill's exposure. Left at OLOS's 50 % they were the one place a
        # sliced galvo program still carried a diode-route power.
        "flat_surface_skin_speed": 48000,
        "flat_surface_skin_power": 70,
        "flat_surface_skin_second_pass_speed": 48000,
        "flat_surface_skin_second_pass_power": 70,
        "slanted_surface_skin_speed": 48000,
        "slanted_surface_skin_power": 70,
        "surface_skin_power": 70,           # Advanced, hidden; same pass

        # NOT overridden on purpose: layer_speed. It is the Z move between
        # layers -- a stage axis on this route -- so the gantry's 1000 mm/min
        # is the right number and a galvo speed would be nonsense for it.
    }

    def process(self, gcode, settings=None, envelope=None):
        settings = settings or {}
        field = float(settings.get("galvo_field_mm", retarget.DEFAULT_FIELD_MM))
        bed = float(settings.get("bed_width", retarget.DEFAULT_BED_MM))

        try:
            routed = retarget.retarget(gcode, field_mm=field, bed_mm=bed)
        except ValueError as exc:
            # The bed not fitting the field is the one case retargeting refuses
            # outright, because the answer is stage tiling and that does not
            # exist yet.
            return PostResult("", [Note("fail", str(exc))], {})

        summary = retarget.summarise(routed)
        notes, spans = check_envelope(routed, envelope, skip_galvo_blocks=True)
        stats = dict(summary)
        stats["machine_spans"] = spans
        stats["lines"] = sum(1 for _ in routed.splitlines())
        stats["field_mm"] = field
        stats["bed_mm"] = bed

        offset = (field - bed) / 2.0
        notes.append(Note("info",
            f"{summary['galvo_blocks']} galvo blocks, "
            f"{summary['stage_blocks']} stage blocks, "
            f"{summary['layer_breaks']} layer breaks. Bed 0..{bed:g} mm maps to "
            f"field {offset:g}..{offset + bed:g} mm -- an offset, never a scale."))

        if summary["galvo_blocks"] == 0:
            notes.append(Note("fail",
                "Nothing was routed to the galvo. Every line was classified as "
                "stage work, which means this is not engine output in the "
                "expected shape."))
        return PostResult(routed, notes, stats)


#: The routes a panel can be built for, in the order they should appear.
POSTS = (GantryPost, GalvoPost)
