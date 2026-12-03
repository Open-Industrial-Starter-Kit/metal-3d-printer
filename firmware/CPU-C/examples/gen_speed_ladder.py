#!/usr/bin/env python3
"""
Generate the galvo mark-speed ladder: speed_<mm/s>.nc, one file per speed.

Why a ladder of files rather than one file swept by setGalvoSpeeds: the last
sweep left the interesting range undecided. It ran as two unannounced batches
(5k/10k/20k/40k, then 40k/60k/100k/150k/200k) and collected one verdict per
batch, so 40,000 mm/s came out good in one and bad in the other and everything
above it is undistinguished. One speed per file, named by that speed, makes a
result impossible to misattribute.

Each file draws **the same geometry twice**: once at REFERENCE_MM_S, which is
deep inside the range already confirmed correct, and then again at the file's
own speed. They are drawn at identical coordinates, so:

    perfectly superimposed      -> the head is keeping up at this speed
    the second one sits inside  -> amplitude attenuation, and the gap is it

That is the measurement in a single photograph. The previous sweep had to
compare photographs taken minutes apart at different speeds, which is what let
a stale jump speed go unnoticed for a whole run.

The shapes are chosen for what they each show:

  square    long straight edges and four sharp corners. Rounding appears at the
            corners, shrinkage as an inset from the reference square.
  circle    drawn as chords, so it tests the curve case. Attenuation shows as a
            smaller radius; at the top of the ladder the chords themselves also
            become coarse, which is a data-path effect rather than a mechanical
            one and looks like a polygon rather than a shrunken circle.
  cross     full-width lines through the centre. Shows whether the centre moves.

Usage:  python3 gen_speed_ladder.py [output_dir]
"""

import math
import os
import sys

#: Field centre, in galvo millimetres. X_MAX_POS_MM / Y_MAX_POS_MM are 250.
CX = CY = 125.0

#: Drawn at this speed first, in every file. Well inside the range confirmed
#: correct to 20,000 mm/s, and fast enough not to dominate the run.
REFERENCE_MM_S = 2000

#: The ladder. 10,000 and 20,000 are controls -- both are inside the confirmed
#: range, so their pairs must superimpose; if they do not, the method is wrong
#: before the open range is reached. The rest is the range the last sweep left
#: undecided.
SPEEDS_MM_S = (10000, 20000, 30000, 40000, 50000, 60000,
               80000, 100000, 150000, 200000)

#: Both figures are drawn for about this long, which decides how many passes
#: each one gets.
#:
#: Equal passes would not do. One pass of the figure takes 0.41 s at the
#: reference speed and 0.004 s at 200,000 mm/s -- a hundred times less light on
#: the test figure than on the reference it is being compared against. In a
#: photograph that reads as "the fast figure disappeared", which is a
#: conclusion about the exposure and not about the scan head. Matching the
#: marked *time* instead means every file in the ladder looks equally bright
#: and runs for about the same two seconds.
EXPOSURE_S = 1.0

SQUARE_MM = 90.0        # 80..170 across the field
CIRCLE_R_MM = 40.0
CIRCLE_SEGMENTS = 72    # 5 degrees per chord, 3.5 mm at r=40
CROSS_MM = 100.0
POWER = 80              # S word, same as the other examples: a PERCENTAGE, so 160 W


def square(out, half):
    out.append(f"G0 X{CX - half:.2f} Y{CY - half:.2f}")
    out.append(f"M3 S{POWER}")
    out.append(f"G1 X{CX + half:.2f} Y{CY - half:.2f}")
    out.append(f"G1 X{CX + half:.2f} Y{CY + half:.2f}")
    out.append(f"G1 X{CX - half:.2f} Y{CY + half:.2f}")
    out.append(f"G1 X{CX - half:.2f} Y{CY - half:.2f}")
    out.append("M5")


def cross(out, half):
    out.append(f"G0 X{CX - half:.2f} Y{CY:.2f}")
    out.append(f"M3 S{POWER}")
    out.append(f"G1 X{CX + half:.2f} Y{CY:.2f}")
    out.append("M5")
    out.append(f"G0 X{CX:.2f} Y{CY - half:.2f}")
    out.append(f"M3 S{POWER}")
    out.append(f"G1 X{CX:.2f} Y{CY + half:.2f}")
    out.append("M5")


def circle(out, r):
    out.append(f"G0 X{CX + r:.2f} Y{CY:.2f}")
    out.append(f"M3 S{POWER}")
    for i in range(1, CIRCLE_SEGMENTS + 1):
        a = 2.0 * math.pi * i / CIRCLE_SEGMENTS
        out.append(f"G1 X{CX + r * math.cos(a):.2f} Y{CY + r * math.sin(a):.2f}")
    out.append("M5")


def figure(out):
    square(out, SQUARE_MM / 2.0)
    cross(out, CROSS_MM / 2.0)
    circle(out, CIRCLE_R_MM)


def path_length_mm():
    """Marked distance in one figure, for the time estimate in the header."""
    chord = 2.0 * CIRCLE_R_MM * math.sin(math.pi / CIRCLE_SEGMENTS)
    return 4.0 * SQUARE_MM + 2.0 * CROSS_MM + CIRCLE_SEGMENTS * chord


def passes_for(speed_mm_s, marked_mm):
    """How many passes give EXPOSURE_S of marking at this speed. At least two,
    so even the slowest figure is drawn more than once."""
    return max(2, round(EXPOSURE_S * speed_mm_s / marked_mm))


def build(speed_mm_s):
    marked = path_length_mm()
    ref_passes = passes_for(REFERENCE_MM_S, marked)
    test_passes = passes_for(speed_mm_s, marked)
    slow_s = marked / REFERENCE_MM_S * ref_passes
    fast_s = marked / speed_mm_s * test_passes

    out = [
        f"; speed_{speed_mm_s}.nc - mark-speed ladder step: {speed_mm_s} mm/s",
        ";",
        f"; Draws the same figure twice per pass: first at {REFERENCE_MM_S} mm/s as a",
        f"; reference, then at {speed_mm_s} mm/s. Identical coordinates, so the two",
        "; superimpose exactly if the scan head is keeping up. If the second figure",
        "; sits INSIDE the first, that gap is amplitude attenuation -- the head being",
        "; driven past its bandwidth -- and the speed is above the usable ceiling.",
        ";",
        "; Watch for: corners rounding, the square and circle shrinking together, and",
        "; whether the crosshair still meets at the centre. Shrinking together is the",
        "; established failure mode; corners rounding without shrinkage would instead",
        "; point at the commanded path, not the mechanics.",
        ";",
        f"; {marked:.0f} mm marked per figure. The reference is drawn {ref_passes} times and",
        f"; the test {test_passes} times, chosen so each gets about {EXPOSURE_S:g} s of marking",
        f"; -- {slow_s:.2f} s and {fast_s:.2f} s here. Equal passes would put a hundred times",
        "; more light on the reference than on a 200,000 mm/s test figure, and a figure",
        "; too dim to photograph is easily mistaken for one the head failed to draw.",
        ";",
        "; BEFORE RUNNING THE LADDER, pin the jump speed:",
        ";",
        '; {"type":"command","commandType":"setGalvoSpeeds","jumpSpeed":20000,'
        '"markSpeed":1000,"target":"cpuc"}',
        ";",
        "; An F word sets the MARK speed only. Jumps always take",
        "; gcode_config.jump_speed_mm_s, which lives in RAM and keeps whatever the last",
        "; session left there until CPU-C reboots -- a stale value turns up as",
        "; unexplained seconds in every result, which is what made a 55 s run model as",
        "; 79 s last time.",
        ";",
        "; 20,000 rather than the 3,000 default because jumps dominate this ladder: the",
        "; test figure is drawn hundreds of times to match the reference's exposure, and",
        "; at 3,000 the file above spends 23 s travelling to mark for 1 s. Jump speed",
        "; does not affect what is being measured -- the laser is off during a jump and",
        "; jumpDelay lets the mirrors settle before the next mark begins -- but it must",
        "; be the SAME for every file, or the reported times are not comparable.",
        ";",
        "; One M611 block and no M610, so the gantry never receives a line.",
        "G21",
        "G90",
        "M611",
    ]

    # The reference block first, then the test block. They are compared by
    # superposition -- on the eye, or in one long exposure -- so the order does
    # not matter, and keeping each speed in one run of lines makes the file
    # readable and keeps one F word per block.
    out.append(f"; ======== reference: {ref_passes} passes at {REFERENCE_MM_S} mm/s ========")
    out.append(f"F{REFERENCE_MM_S * 60}")
    for p in range(ref_passes):
        figure(out)
    out.append(f"; ======== test: {test_passes} passes at {speed_mm_s} mm/s ========")
    out.append(f"F{speed_mm_s * 60}")
    for p in range(test_passes):
        figure(out)

    # No trailing M5: every figure ends with one, so the program already
    # finishes gated off and an extra would only unbalance the M3/M5 count that
    # makes the file checkable.
    out.append("")
    return "\n".join(out)


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(
        os.path.abspath(__file__))
    target = os.path.join(target, "speed_ladder")
    os.makedirs(target, exist_ok=True)
    for speed in SPEEDS_MM_S:
        path = os.path.join(target, f"speed_{speed}.nc")
        text = build(speed)
        with open(path, "w") as f:
            f.write(text)
        print(f"{os.path.basename(path):22s} {len(text.splitlines()):5d} lines"
              f"  {len(text) / 1024:5.1f} KB")
    print(f"\n{len(SPEEDS_MM_S)} files in {target}")


if __name__ == "__main__":
    main()
