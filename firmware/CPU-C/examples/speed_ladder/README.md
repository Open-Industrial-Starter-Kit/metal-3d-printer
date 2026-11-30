# Mark-speed ladder

Ten galvo-only files, one per mark speed, to settle where the scan head stops
keeping up.

## What this is for

Shapes are confirmed correct to **20,000 mm/s**. Above that the boundary is not
pinned: the earlier sweep ran as two unannounced batches — 5k/10k/20k/40k, then
40k/60k/100k/150k/200k — and collected one verdict per batch, so 40,000 came out
good in one and bad in the other, and everything above it is undistinguished.

One speed per file, named by that speed, makes a result impossible to
misattribute to the wrong batch.

## What each file does

Every file draws **the same figure twice**: first at 2,000 mm/s as a reference,
then at the file's own speed. Identical coordinates, so

| What you see | What it means |
| --- | --- |
| One figure — the two superimpose | The head is keeping up at this speed. |
| A second figure **inside** the first | Amplitude attenuation. That gap *is* the error, and it is measurable against the 90 mm square. |
| Corners rounded, size unchanged | Something other than the mechanics — look at the commanded path, not the head. |

That is the whole measurement, in one photograph. The earlier sweep had to
compare photographs taken minutes apart at different speeds, which is how a
stale jump speed went unnoticed for an entire run.

The figure is a 90 mm square (sharp corners, straight edges), a 100 mm crosshair
(does the centre still meet?) and a 40 mm-radius circle in 72 chords (the curve
case). 811 mm of marking per figure.

The reference is drawn twice and the test figure as many times as it takes to
match that exposure — 2 passes at 10,000 mm/s, 247 at 200,000. Equal passes
would put a hundred times more light on the reference, and a test figure too
dim to photograph looks exactly like one the head failed to draw.

## Before you start

Pin the jump speed, once:

```json
{"type":"command","commandType":"setGalvoSpeeds","jumpSpeed":20000,"markSpeed":1000,"target":"cpuc"}
```

`gcode_config` lives in RAM and keeps whatever the last session left in it until
CPU-C reboots. An `F` word sets the **mark** speed only, so a stale jump speed
would sit in every result as unexplained seconds — which is what made a 55 s run
model as 79 s last time.

20,000 rather than the 3,000 default because jumps dominate this ladder: the
test figure is drawn hundreds of times, and at 3,000 the fastest file spends
23 s travelling in order to mark for 1 s. Jump speed does not affect what is
being measured — the laser is off during a jump, and `jumpDelay` lets the
mirrors settle before the next mark — but it must be the same for every file or
the reported times are not comparable.

With it pinned, each file runs in 2 to 5 seconds and the whole ladder is about
31 seconds of scanning.

## Running

Upload a file to the SD card and start it like any other job; it is a single
`M611` block with no `M610`, so the gantry never receives a line and X/Y stay
where they are. Work **upwards** through the ladder and write the verdict down
before loading the next file — announcing the speed after the fact is what made
the last set of results ambiguous.

`speed_10000.nc` and `speed_20000.nc` are controls. Both are inside the range
already confirmed correct, so their two figures must superimpose. If they do
not, something is wrong with the method or the setup, and it is worth finding
out before reading anything into the open range.

## Results

| Speed (mm/s) | Superimposed? | Shrinkage | Corners | Notes |
| --- | --- | --- | --- | --- |
| 10,000 (control) | | | | |
| 20,000 (control) | | | | |
| 30,000 | | | | |
| 40,000 | | | | |
| 50,000 | | | | |
| 60,000 | | | | |
| 80,000 | | | | |
| 100,000 | | | | |
| 150,000 | | | | |
| 200,000 | | | | |

## A caveat at the top of the ladder

At 200,000 mm/s the commanded positions are 1.99 mm apart — the XY2-100 frame
rate is fixed at 100.3 kHz, and speed is only how far the galvo is told to move
between frames. The circle's chords are 3.5 mm, so they are drawn in two steps
each. If the circle starts looking like a polygon rather than a smaller circle,
that is the commanded path becoming coarse and not the head failing; the square
and the crosshair are unaffected and remain the better evidence up there.

## Regenerating

`python3 ../gen_speed_ladder.py` rewrites all ten. The speeds, geometry,
reference speed and exposure are constants at the top of that file.

## This does not constrain printing

LPBF mark speed is set by energy density, `E = P/(v·h)`: the RFL-C200A at 200 W
with 100 µm hatch gives 2.0 J/mm² at 1,000 mm/s. Real scanning will run
500–3,000 mm/s, far below anything this ladder is probing. The ceiling matters
for drawing test patterns quickly, not for parts.
