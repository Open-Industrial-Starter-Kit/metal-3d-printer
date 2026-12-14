#!/usr/bin/env python3
"""
Generate the galvo pattern set: <pattern>_<speed>.nc, galvo only.

These are for watching the scan head, not for printing. Every file is one
``M611`` block with no ``M610`` and no ``M600``, which means:

  - the gantry never receives a line, so X/Y/Z/A/B do not move
  - no layer break, so **no recoat routine runs** -- nothing sweeps, the
    reservoir does not index and the piston stays put

So a file can be started and watched on its own, repeatedly, with the build
chamber as it is. ``M600`` is what makes CPU-B drive CPU-A, and there isn't one.

Each pattern is emitted at 2000, 4000 and 8000 mm/s as three files with
**identical geometry** -- only the ``F`` word differs. That is the point: the
same figure at three speeds is a comparison, and geometry that changed with
speed would not be.


Chord length, and why these are not sampled finely
--------------------------------------------------
The interpreter settles after every marking move and gates the beam off at the
start of the next one (``gcode.cpp``, ``mark_delay_frames`` = 20 and
``laser_on_delay_frames`` = 5 by default, 10 us a frame). Per ``G1`` that is
200 us of stationary dwell and 50 us of travel with the beam off -- and at
8000 mm/s, 50 us is 0.4 mm of unmarked line.

A circle cut into 1 mm chords therefore marks 0.6 mm and skips 0.4 mm of every
millimetre: a dotted circle, drawn at an effective 2800 mm/s rather than 8000.
Finer sampling makes it worse, which is the opposite of the intuition.

So curves here are decimated to the longest chord that still stays within
SAG_TOL of the true curve, capped at MAX_CHORD. At r=75 that gives 6 mm chords
deviating 0.06 mm -- straight to the eye -- and the beam-off share falls to
7% at 8000 mm/s.

To see a curve with no dotting at all, zero the two delays first:

    {"type":"command","commandType":"setGalvoSpeeds",
     "markDelay":0,"laserOnDelay":0,"jumpDelay":30,"target":"cpuc"}

That is sound for these smooth curves and wrong for a real part, where the
dwell is what stops a corner being rounded off. ``hilbert`` is the pattern that
shows the difference, being nothing but corners.

Jump speed is NOT set by an F word -- ``F`` is the mark speed only, and jumps
always use the configured ``jumpSpeed``. Pin it before a run so the gaps
between figures are not also a variable:

    {"type":"command","commandType":"setGalvoSpeeds","jumpSpeed":20000,"target":"cpuc"}

Usage:  python3 gen_patterns.py [output_dir]
"""

import math
import os
import sys

# ── field ───────────────────────────────────────────────────────────────────
#: Field centre, in galvo millimetres. The field is 250 x 250.
CX = CY = 125.0
FIELD = 250.0
#: Nothing is emitted closer than this to an edge; a pattern that would is a bug.
EDGE_MARGIN = 10.0

#: S word. The laser is not armed by any of this: a file sets the gate and the
#: level, and Laser_EN is the operator's (setLaserArmed). On an unarmed machine
#: this is a PWM setpoint and nothing more.
POWER = 80            # S word: a PERCENTAGE of full scale (GCODE_S_MAX = 100), so 160 W

#: (mm/s, filename suffix). mm/s * 60 is the F word, grbl's mm/min.
SPEEDS = ((2000, "2k"), (4000, "4k"), (8000, "8k"))

#: Max deviation of the true curve from the chord that replaces it, mm.
SAG_TOL = 0.06
#: Longest chord emitted, mm. Bounds how stale a straight-line approximation
#: can get on a curve whose radius is large.
MAX_CHORD = 6.0

#: How many times each file draws its figure.
#:
#: One pass is 0.2-5 s, which is a flash rather than something to watch. Thirty
#: makes the shortest file run half a minute and the longest a few minutes, and
#: a pattern on screen long enough to study is the whole point of the set.
#:
#: Equal passes at every speed means the 8000 mm/s file runs a quarter as long
#: as the 2000 mm/s one and puts down a quarter of the energy per millimetre.
#: That is right for watching the mirrors and wrong for photographing marks in
#: powder; if these are ever used for the latter, match the TIME rather than
#: the passes, or the fast file reads as a head that failed rather than one
#: that was dim.
PASSES = 30

#: The all-patterns reels: (mm/s, filename tag, cycles).
#:
#: Cycles differ per speed on purpose. A cycle costs about 6.6 s at 4000 mm/s and
#: 3.6 s at 8000, so equal cycle counts would make the fast reel half the length
#: of the slow one -- and the fast one is the one you want to leave running. The
#: counts below give each reel a comparable wall time instead.
#:
#: The 4 MB block limit no longer caps these: every cycle is its own M611 block
#: of roughly 44 KB, so the FILE may be any size the card holds. Only a block has
#: to fit in PSRAM.
REELS = (
    (4000, "4k",  50),
    (8000, "8k", 150),
)

#: CPU-C buffers a whole block in PSRAM: LAYER_CAPACITY_BYTES in layer.h. None
#: of these files contains an M600, so each one IS a single block and must fit
#: under this whole. It refuses loudly rather than truncating -- "layerTooLarge"
#: from startLayerTransfer, "layerOverflow" part way in -- but a file that only
#: fails at the machine is a file that wasted an upload, so the generator
#: checks it here.
BLOCK_LIMIT_BYTES = 4 * 1024 * 1024
#: Leave headroom: CPU-B prepends a bounds metadata line to every transfer.
BLOCK_WARN_BYTES = 3_600_000


# ── geometry helpers ────────────────────────────────────────────────────────

def sample(fn, t0, t1, n):
    """Dense parametric sample. Decimated afterwards, so n only has to be
    fine enough not to miss a feature -- it is not the output resolution."""
    return [fn(t0 + (t1 - t0) * i / n) for i in range(n + 1)]


def decimate(pts, tol=SAG_TOL, cmax=MAX_CHORD):
    """Longest chords that stay within ``tol`` of the sampled curve.

    A forward walk rather than Douglas-Peucker: the cap on chord length makes
    the window short, and walking forward keeps the vertices a subset of the
    input in order, which matters for a closed curve.
    """
    if len(pts) < 3:
        return list(pts)
    out = [pts[0]]
    n = len(pts)
    i = 0
    while i < n - 1:
        best = i + 1
        j = i + 1
        while j < n:
            ax, ay = pts[i]
            bx, by = pts[j]
            dx, dy = bx - ax, by - ay
            L = math.hypot(dx, dy)
            if L > cmax:
                break
            ok = True
            if L > 1e-12:
                for k in range(i + 1, j):
                    px, py = pts[k]
                    if abs((px - ax) * dy - (py - ay) * dx) / L > tol:
                        ok = False
                        break
            if not ok:
                break
            best = j
            j += 1
        out.append(pts[best])
        i = best
    return out


def circle(cx, cy, r, n=720):
    return sample(lambda t: (cx + r * math.cos(t), cy + r * math.sin(t)),
                  0.0, 2 * math.pi, n)


# ── emission ────────────────────────────────────────────────────────────────

class Prog:
    """Accumulates one pattern: polylines, plus the marked length."""

    def __init__(self, lite=False):
        self.paths = []       # list of list[(x, y)]
        self.marked = 0.0
        self.moves = 0
        # The reel trades smoothness for room. A curve held to 0.3 mm instead
        # of 0.06 needs roughly half the vertices, and at a glance, running,
        # among thirteen other figures, nobody is measuring the sagitta on a
        # 75 mm circle. The pattern's own file keeps the tight tolerance.
        self.tol = 0.3 if lite else SAG_TOL
        self.cmax = 12.0 if lite else MAX_CHORD

    def add(self, pts, closed=False, raw=False):
        """``raw`` skips decimation, for geometry that is already polygonal."""
        pts = list(pts)
        if len(pts) < 2:
            return
        if not raw:
            pts = decimate(pts, self.tol, self.cmax)
        if closed and (abs(pts[0][0] - pts[-1][0]) > 1e-9
                       or abs(pts[0][1] - pts[-1][1]) > 1e-9):
            pts.append(pts[0])
        for x, y in pts:
            if not (EDGE_MARGIN <= x <= FIELD - EDGE_MARGIN
                    and EDGE_MARGIN <= y <= FIELD - EDGE_MARGIN):
                raise ValueError(f"point outside the usable field: {x:.2f},{y:.2f}")
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            self.marked += math.hypot(x1 - x0, y1 - y0)
        self.moves += len(pts) - 1
        self.paths.append(pts)

    def lines(self, fresh_block=False, feed=0.0):
        """G-code for this pattern, with every redundant character left out.

        Two savings, and they are what makes 30 passes fit under the 4 MB block
        limit rather than needing 8.

        An omitted X or Y keeps the current position (``gcode.cpp``: ``float nx
        = s_x, ny = s_y`` before either word is read). The space-filling curves
        here move along one axis at a time, so half of all their words are a
        coordinate restating itself -- ``hilbert`` is 44% smaller for dropping
        them, and the file on the card is the same path.

        Trailing zeros go too. Three decimals is the right precision to print:
        the XY2-100 word is 16 bits across a 250 mm field, so a DAC step is
        0.0038 mm and two decimals would be coarser than the hardware. But
        "125.000" and "125" are the same number to the parser.
        """
        out = []
        lx = ly = None

        if fresh_block:
            # A new M611 block is a new program to CPU-C: startLayer calls
            # gcode_start(), which resets the modal state. Two consequences.
            #
            # The F word does NOT carry over -- s_feed_mm_s goes back to 0 and the
            # interpreter falls back on the configured markSpeed. Without this the
            # first pass would run at the file's speed and the other 29 at whatever
            # setGalvoSpeeds was last left at.
            #
            # And the position cache must be dropped, so the block opens with BOTH
            # X and Y. startLayer seeds the interpreter from the mirrors' actual
            # position, but a block whose first G0 omitted a word because the
            # previous block happened to end there would be relying on that, and a
            # block has to stand on its own.
            out.append("M611")
            out.append(f"F{feed:.0f}")

        def words(x, y):
            nonlocal lx, ly
            sx = f"{x:.3f}".rstrip("0").rstrip(".") or "0"
            sy = f"{y:.3f}".rstrip("0").rstrip(".") or "0"
            w = ""
            if sx != lx:
                w += f" X{sx}"
            if sy != ly:
                w += f" Y{sy}"
            lx, ly = sx, sy
            return w

        for pts in self.paths:
            w = words(*pts[0])
            # No words means the beam is already there: the jump is a no-op, and
            # emitting it would cost a frame and a jumpDelay to go nowhere.
            if w:
                out.append("G0" + w)
            out.append(f"M3 S{POWER}")
            for x, y in pts[1:]:
                w = words(x, y)
                if w:                      # drops duplicate points outright
                    out.append("G1" + w)
            out.append("M5")
        return out


# ── marching squares, for the implicit patterns ─────────────────────────────

def contour(fn, x0, y0, x1, y1, nx, ny, level=0.0):
    """Polylines of ``fn == level`` over the box, by marching squares."""
    xs = [x0 + (x1 - x0) * i / nx for i in range(nx + 1)]
    ys = [y0 + (y1 - y0) * j / ny for j in range(ny + 1)]
    g = [[fn(x, y) - level for y in ys] for x in xs]

    def ip(pa, va, pb, vb):
        t = 0.5 if vb == va else va / (va - vb)
        return (pa[0] + (pb[0] - pa[0]) * t, pa[1] + (pb[1] - pa[1]) * t)

    segs = []
    for i in range(nx):
        for j in range(ny):
            p = [(xs[i], ys[j]), (xs[i + 1], ys[j]),
                 (xs[i + 1], ys[j + 1]), (xs[i], ys[j + 1])]
            v = [g[i][j], g[i + 1][j], g[i + 1][j + 1], g[i][j + 1]]
            cross = []
            for k in range(4):
                a, b = k, (k + 1) % 4
                if (v[a] > 0) != (v[b] > 0):
                    cross.append(ip(p[a], v[a], p[b], v[b]))
            if len(cross) == 2:
                segs.append((cross[0], cross[1]))
            elif len(cross) == 4:
                # Saddle. The centre value says which way the two branches run;
                # guessing instead joins the wrong pairs and welds separate
                # struts together at their narrowest point.
                c = sum(v) / 4.0
                if (c > 0) == (v[0] > 0):
                    segs.append((cross[0], cross[1]))
                    segs.append((cross[2], cross[3]))
                else:
                    segs.append((cross[3], cross[0]))
                    segs.append((cross[1], cross[2]))
    return stitch(segs)


def stitch(segs):
    """Join segments sharing an endpoint into polylines.

    Exact float equality is sound here: a crossing on the edge between two
    cells is computed from the same pair of corner values both times.
    """
    def key(p):
        return (round(p[0], 7), round(p[1], 7))

    pos, nbr, edges = {}, {}, set()
    for a, b in segs:
        ka, kb = key(a), key(b)
        if ka == kb:
            continue
        pos[ka], pos[kb] = a, b
        nbr.setdefault(ka, []).append(kb)
        nbr.setdefault(kb, []).append(ka)
        edges.add(frozenset((ka, kb)))

    polys = []
    while edges:
        ka, kb = tuple(next(iter(edges)))
        edges.discard(frozenset((ka, kb)))
        chain = [ka, kb]
        for _ in range(2):                 # grow one end, flip, grow the other
            while True:
                tail = chain[-1]
                nxt = None
                for c in nbr.get(tail, ()):
                    if frozenset((tail, c)) in edges:
                        nxt = c
                        break
                if nxt is None:
                    break
                edges.discard(frozenset((tail, nxt)))
                chain.append(nxt)
            chain.reverse()
        polys.append([pos[c] for c in chain])
    return polys


def hatch(inside, x0, y0, x1, y1, pitch, angle_deg=45.0, step=0.3):
    """Parallel fill of wherever ``inside`` is true, as list[(a, b)] spans.

    Sampled along each scan line and then bisected at the two ends of every
    run, rather than clipped against polygons: the implicit patterns here have
    no polygon to clip against, and three bisections put an edge inside
    0.04 mm, which is finer than the beam.
    """
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    half = math.hypot(x1 - x0, y1 - y0) / 2

    def at(u, v):
        return (cx + u * ca - v * sa, cy + u * sa + v * ca)

    def refine(u_out, u_in, v):
        for _ in range(3):
            m = (u_out + u_in) / 2
            if inside(*at(m, v)):
                u_in = m
            else:
                u_out = m
        return u_in

    spans = []
    v = -half
    while v <= half:
        u, run = -half, None
        while u <= half:
            hit = inside(*at(u, v))
            if hit and run is None:
                run = refine(u - step, u, v)
            elif not hit and run is not None:
                spans.append((at(run, v), at(refine(u, u - step, v), v)))
                run = None
            u += step
        if run is not None:
            spans.append((at(run, v), at(half, v)))
        v += pitch
    return spans


# ── the patterns ────────────────────────────────────────────────────────────

PATTERNS = {}


def pattern(doc):
    def deco(fn):
        PATTERNS[fn.__name__] = (fn, doc)
        return fn
    return deco


@pattern("Concentric circles, r=12..78. Roundness and radius: at a speed the "
         "head cannot hold, every ring shrinks toward the centre and the gaps "
         "between them stay put, so the error is read off the outermost ring.")
def circles(lite=False):
    p = Prog(lite)
    r = 12.0
    while r <= 78.1:
        p.add(circle(CX, CY, r), closed=True)
        r += 22.0 if lite else 11.0
    p.add([(CX - 6, CY), (CX + 6, CY)], raw=True)
    p.add([(CX, CY - 6), (CX, CY + 6)], raw=True)
    return p


@pattern("One unbroken Archimedean spiral, r=5..80 over 15 turns. Curvature "
         "changes continuously, so the radius at which the spiral starts to "
         "lag is the bandwidth limit read directly off the part.")
def spiral(lite=False):
    p = Prog(lite)
    turns = 4.0 if lite else 15.0
    r0, r1 = 5.0, 80.0

    def f(t):
        r = r0 + (r1 - r0) * t
        a = 2 * math.pi * turns * t
        return (CX + r * math.cos(a), CY + r * math.sin(a))

    p.add(sample(f, 0.0, 1.0, 2400 if lite else 6000))
    return p


@pattern("Four nested lemniscates of Bernoulli. The waist is the test: the two "
         "lobes cross at a point the mirrors reach at full speed from opposite "
         "directions, which is where overshoot shows first.")
def infinity(lite=False):
    p = Prog(lite)

    def lem(a):
        def f(t):
            d = 1.0 + math.sin(t) ** 2
            return (CX + a * math.sqrt(2) * math.cos(t) / d,
                    CY + a * math.sqrt(2) * math.cos(t) * math.sin(t) / d)
        return f

    for a in ((58.0, 30.0) if lite else (58.0, 44.0, 30.0, 16.0)):
        p.add(sample(lem(a), 0.0, 2 * math.pi, 2000), closed=True)
    return p


@pattern("Two superimposed rose curves, r = A cos(k0): five broad petals and "
         "sixteen narrow ones. The narrow petals turn through 180 degrees in a "
         "few millimetres and are the sharpest demand in the set.")
def rose(lite=False):
    p = Prog(lite)

    def r_of(a, k):
        def f(t):
            r = a * math.cos(k * t)
            return (CX + r * math.cos(t), CY + r * math.sin(t))
        return f

    p.add(sample(r_of(80.0, 5), 0.0, math.pi, 3000), closed=True)
    if not lite:
        p.add(sample(r_of(52.0, 8), 0.0, 2 * math.pi, 4000), closed=True)
    return p


@pattern("Three Lissajous figures, 3:4, 5:4 and 5:6. Both axes are driven "
         "sinusoidally at once at different frequencies, which is the case a "
         "single-axis sweep never reaches: X and Y mismatched in phase show up "
         "as a figure that is twisted rather than merely smaller.")
def lissajous(lite=False):
    p = Prog(lite)
    figs = ((3, 4, 82.0, math.pi / 2),) if lite else (
        (3, 4, 82.0, math.pi / 2), (5, 4, 58.0, math.pi / 2),
        (5, 6, 34.0, math.pi / 2))
    for (a, b, amp, ph) in figs:
        def f(t, a=a, b=b, amp=amp, ph=ph):
            return (CX + amp * math.sin(a * t + ph), CY + amp * math.sin(b * t))
        p.add(sample(f, 0.0, 2 * math.pi, 4000), closed=True)
    return p


@pattern("A Hilbert curve, order 5, in a 170 mm square. Nothing but right "
         "angles -- 1023 of them -- so it is the pattern that shows what the "
         "settling delays buy: with markDelay at 0 the corners round off into "
         "a woven blur, with 20 they stay square and the file takes longer.")
def hilbert(lite=False):
    order = 4 if lite else 5
    n = 1 << order
    side = 170.0
    step = side / (n - 1)
    x0 = CX - side / 2
    y0 = CY - side / 2

    pts = []

    def walk(x, y, xi, xj, yi, yj, depth):
        """Classic recursive Hilbert, emitting the cell centre at the bottom."""
        if depth <= 0:
            pts.append((x + (xi + yi) / 2, y + (xj + yj) / 2))
            return
        walk(x, y, yi / 2, yj / 2, xi / 2, xj / 2, depth - 1)
        walk(x + xi / 2, y + xj / 2, xi / 2, xj / 2, yi / 2, yj / 2, depth - 1)
        walk(x + xi / 2 + yi / 2, y + xj / 2 + yj / 2,
             xi / 2, xj / 2, yi / 2, yj / 2, depth - 1)
        walk(x + xi / 2 + yi, y + xj / 2 + yj,
             -yi / 2, -yj / 2, -xi / 2, -xj / 2, depth - 1)

    walk(x0, y0, side, 0.0, 0.0, side, order)

    p = Prog(lite)
    # Collinear runs merged, nothing else: a Hilbert curve walks several cells
    # in a straight line often, and leaving those as separate G1s would pay the
    # settling dwell for a corner that is not there.
    p.add(decimate(pts, tol=1e-6, cmax=1e9), raw=True)
    _ = step
    return p


def _strut(px, py, ax, ay, bx, by, ra, rb):
    """Distance to a segment whose radius varies along it. Tapered struts are
    what makes an optimised shape look optimised -- material where the load is."""
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    r = ra + (rb - ra) * t
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)) - r


def _smin(a, b, k):
    h = max(0.0, k - abs(a - b)) / k
    return min(a, b) - h * h * k * 0.25


def _smax(a, b, k):
    return -_smin(-a, -b, k)


#: A truss that reads as topology-optimised: two support pads on a left-hand
#: flange, one load pad on the right, tapered chords between them and a lighter
#: X-brace in the middle. Smooth-unioned, so the joints carry fillets rather
#: than the notches a plain union leaves, which is exactly the difference
#: between an optimiser's output and a stick figure of one.
_MEMBERS = (
    #  ax     ay      bx     by     ra    rb
    (  14.0,  20.0,   14.0, 150.0,   8.0,  8.0),   # mounting flange
    (  14.0, 146.0,   72.0, 122.0,   7.0,  5.0),   # upper chord, tapering
    (  72.0, 122.0,  118.0,  96.0,   5.0,  5.0),   #   toward the load
    ( 118.0,  96.0,  156.0,  85.0,   5.0,  8.0),
    (  14.0,  24.0,   72.0,  48.0,   7.0,  5.0),   # lower chord
    (  72.0,  48.0,  118.0,  74.0,   5.0,  5.0),
    ( 118.0,  74.0,  156.0,  85.0,   5.0,  8.0),
    (  72.0, 122.0,   72.0,  48.0,   3.5,  3.5),   # post
    (  72.0, 122.0,  118.0,  74.0,   2.8,  2.8),   # X-brace, the lightest
    (  72.0,  48.0,  118.0,  96.0,   2.8,  2.8),   #   members in the frame
    (  14.0,  85.0,   72.0,  85.0,   3.0,  3.0),   # tie across the big void
)
_HOLES = ((14.0, 34.0, 4.5), (14.0, 136.0, 4.5), (156.0, 85.0, 4.0))
_ORG_OFF = (CX - 85.0, CY - 85.0)


def _organic_sdf(x, y):
    px, py = x - _ORG_OFF[0], y - _ORG_OFF[1]
    d = 1e9
    for m in _MEMBERS:
        d = _smin(d, _strut(px, py, *m), 3.5)
    for hx, hy, hr in _HOLES:
        d = _smax(d, hr - math.hypot(px - hx, py - hy), 2.0)
    return d


@pattern("A topology-optimised bracket: tapered chords between two support "
         "pads and a load pad, smooth-unioned so every joint is filleted, "
         "contoured by marching squares and filled at 45 degrees on a 1 mm "
         "pitch. The realistic LPBF case -- long hatch strokes inside a "
         "curved border, and a jump between every one of them.")
def organic(lite=False):
    p = Prog(lite)
    ox, oy = _ORG_OFF
    n = 140 if lite else 200
    for poly in contour(_organic_sdf, ox + 2, oy + 2, ox + 168, oy + 168, n, n):
        p.add(poly)
    if not lite:
        for a, b in hatch(lambda x, y: _organic_sdf(x, y) < -0.4,
                          ox + 2, oy + 2, ox + 168, oy + 168, 1.0, 45.0):
            p.add([a, b], raw=True)
    return p


_GY_L = 56.0          # unit cell, mm
_GY_Z = 0.85          # the z the surface is cut at, radians
_GY_T = 0.42          # half-thickness in field units, so the walls have width
_GY_R = 78.0          # the coupon is round


def _gyroid(x, y):
    X = 2 * math.pi * (x - CX) / _GY_L
    Y = 2 * math.pi * (y - CY) / _GY_L
    Z = _GY_Z
    return (math.sin(X) * math.cos(Y) + math.sin(Y) * math.cos(Z)
            + math.sin(Z) * math.cos(X))


def _clip_circle(poly, cx, cy, r):
    """Split a polyline where it leaves the disc. Marching squares runs over a
    box, and a round coupon looks like a coupon rather than a cropped field."""
    def ins(p):
        return math.hypot(p[0] - cx, p[1] - cy) <= r

    def cut(a, b):
        lo, hi = 0.0, 1.0
        for _ in range(24):
            m = (lo + hi) / 2
            q = (a[0] + (b[0] - a[0]) * m, a[1] + (b[1] - a[1]) * m)
            if ins(q) == ins(a):
                lo = m
            else:
                hi = m
        m = (lo + hi) / 2
        return (a[0] + (b[0] - a[0]) * m, a[1] + (b[1] - a[1]) * m)

    out, cur = [], []
    for a, b in zip(poly, poly[1:]):
        if ins(a):
            cur.append(a)
            if not ins(b):
                cur.append(cut(a, b))
                out.append(cur)
                cur = []
        elif ins(b):
            cur = [cut(a, b)]
    if ins(poly[-1]):
        cur.append(poly[-1])
    if len(cur) > 1:
        out.append(cur)
    return [c for c in out if len(c) > 1]


@pattern("A gyroid slice, 56 mm cell, on a 156 mm disc -- the lattice an SLS "
         "coupon is actually full of. Both walls of the thickened surface are "
         "contoured and the solid between them is filled at 1 mm, so this is "
         "the set's heaviest file and the closest to a real layer.")
def gyroid(lite=False):
    p = Prog(lite)
    lo, hi = CX - _GY_R - 2, CX + _GY_R + 2
    n = 150 if lite else 260
    for level in (_GY_T, -_GY_T):
        for poly in contour(_gyroid, lo, lo, hi, hi, n, n, level=level):
            for piece in _clip_circle(poly, CX, CY, _GY_R):
                p.add(piece)
    p.add(circle(CX, CY, _GY_R), closed=True)

    def inside(x, y):
        return (abs(_gyroid(x, y)) < _GY_T
                and math.hypot(x - CX, y - CY) < _GY_R - 0.5)

    if not lite:
        for a, b in hatch(inside, lo, lo, hi, hi, 1.0, 45.0):
            p.add([a, b], raw=True)
    return p


# ── L-system fractals ───────────────────────────────────────────────────────
#
# Five of the patterns below are turtle walks over a rewritten string, which is
# the compact way to express a family whose members differ only in their
# production rules. They earn their place for the same reason ``hilbert`` does:
# a path that is nothing but corners is the hardest thing to ask of a scan
# head, and each of these asks it with a different corner angle and a different
# distribution of straight runs between corners.

def lsystem(axiom, rules, depth):
    s = axiom
    for _ in range(depth):
        s = "".join(rules.get(c, c) for c in s)
    return s


def turtle(seq, angle_deg, draw):
    """Walk a rewritten string. ``draw`` is the set of symbols that move."""
    pts = [(0.0, 0.0)]
    x = y = 0.0
    a = 0.0
    d = math.radians(angle_deg)
    for c in seq:
        if c in draw:
            x += math.cos(a)
            y += math.sin(a)
            pts.append((x, y))
        elif c == "+":
            a += d
        elif c == "-":
            a -= d
    return pts


def fit(pts, size=170.0):
    """Scale and centre into the field, preserving aspect."""
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    k = size / max(w, h, 1e-9)
    mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return [(CX + (q[0] - mx) * k, CY + (q[1] - my) * k) for q in pts]


def _fractal(p, axiom, rules, depth, angle, draw, size=170.0):
    pts = fit(turtle(lsystem(axiom, rules, depth), angle, draw), size)
    # Collinear runs merged and nothing else. These curves walk several cells in
    # a straight line often, and leaving each cell as its own G1 would pay the
    # settling dwell for a corner that is not there -- on `peano` that is a
    # third of the moves and a third of the run time, spent standing still.
    p.add(decimate(pts, tol=1e-6, cmax=1e9), raw=True)
    return p


@pattern("A Moore curve, order 5: four Hilbert quadrants joined into a single "
         "CLOSED loop. Same weave as hilbert and no start or finish, so the "
         "beam never jumps -- the one pattern in the set that is one unbroken "
         "path from first move to last.")
def moore(lite=False):
    return _fractal(Prog(lite), "LFL+F+LFL",
                    {"L": "-RF+LFL+FR-", "R": "+LF-RFR-FL+"},
                    3 if lite else 4, 90.0, {"F"})


@pattern("A Peano curve, order 3: 729 cells on a 27x27 grid, denser than "
         "hilbert and woven the other way. Where hilbert turns, peano often "
         "runs straight through three cells, so after collinear merging it "
         "has longer strokes and fewer corners than its cell count suggests.")
def peano(lite=False):
    return _fractal(Prog(lite), "X",
                    {"X": "XFYFX+F+YFXFY-F-XFYFX",
                     "Y": "YFXFY-F-XFYFX+F+YFXFY"},
                    2 if lite else 3, 90.0, {"F"})


@pattern("A Heighway dragon, order 12. Right angles like hilbert, but the "
         "straight runs are wildly uneven -- some single cells, some long -- "
         "so acceleration demand changes constantly rather than settling into "
         "a rhythm the head can get used to.")
def dragon(lite=False):
    return _fractal(Prog(lite), "FX", {"X": "X+YF+", "Y": "-FX-Y"},
                    9 if lite else 12, 90.0, {"F"}, size=160.0)


@pattern("A Gosper flowsnake, order 4: a hexagonal space-filling curve. Every "
         "corner is 60 degrees rather than 90, which is the sharper turn, and "
         "the whole thing tiles into that distinctive ragged hexagon.")
def gosper(lite=False):
    return _fractal(Prog(lite), "A",
                    {"A": "A-B--B+A++AA+B-", "B": "+A-BB--B-A++A+B"},
                    3 if lite else 4, 60.0, {"A", "B"})


@pattern("A Koch snowflake, order 4: 768 segments and three-fold symmetry. "
         "The corners alternate 60 and 120 degrees on a closed outline, so "
         "overshoot shows as the points of the flake blunting while the flat "
         "runs between them stay true.")
def koch(lite=False):
    return _fractal(Prog(lite), "F--F--F", {"F": "F+F--F+F"},
                    3 if lite else 4, 60.0, {"F"}, size=165.0)


@pattern("Three hypotrochoids -- a spirograph. Pure continuous curve with no "
         "corner anywhere, which makes it the control for every pattern that "
         "is all corners: if these come out clean and hilbert does not, the "
         "problem is settling and not bandwidth.")
def spirograph(lite=False):
    p = Prog(lite)
    # R and r share a factor on purpose: the curve closes after r/gcd(R, r)
    # revolutions, and a coprime pair takes 25 of them -- ten metres of marking
    # for one figure, which is a file rather than a flourish.
    figs = ((84.0, 24.0, 44.0),) if lite else (
        (84.0, 20.0, 36.0), (84.0, 24.0, 44.0), (84.0, 35.0, 28.0))
    for R, r, d in figs:
        turns = int(r / math.gcd(int(R), int(r)))

        def f(t, R=R, r=r, d=d):
            k = (R - r) / r
            return (CX + (R - r) * math.cos(t) + d * math.cos(k * t),
                    CY + (R - r) * math.sin(t) - d * math.sin(k * t))

        p.add(sample(f, 0.0, 2 * math.pi * turns, 400 * turns), closed=True)
    return p



# ── files ────────────────────────────────────────────────────────────────────

HEADER = """\
; {name}{tag} - {speed} mm/s
;
; {doc}
;
; GALVO ONLY. One M611 block, no M610 and no M600, so the gantry receives
; nothing and NO RECOAT ROUTINE RUNS: no sweep, no reservoir index, no piston
; move. Safe to run and re-run with the chamber as it is.
;
; {marked:.0f} mm marked over {moves} moves in {paths} figures, per pass.
; At {speed} mm/s that is {t_mark:.2f} s of travel plus {t_delay:.2f} s of
; settling dwell ({pct:.0f}% of a pass), so {t_tot:.2f} s a pass.
;
; Drawn {passes} times: about {t_all:.0f} s in all.
;
; An F word is the MARK speed only. Jumps use the configured jumpSpeed, so pin
; it or the gaps between figures vary between files:
;   {{"type":"command","commandType":"setGalvoSpeeds","jumpSpeed":20000,"target":"cpuc"}}
;
; For continuous curves with no beam-off dotting, zero the delays:
;   {{"type":"command","commandType":"setGalvoSpeeds","markDelay":0,"laserOnDelay":0,"target":"cpuc"}}
; Right for smooth figures, wrong for a real part -- the dwell is what keeps a
; corner square. Defaults are markDelay 20, laserOnDelay 5, in 10 us frames.
;
; Each pass is its OWN M611 block, so CPU-B transfers and scans one pass at a
; time instead of loading the whole file first. That is what keeps Pause and
; Stop alive: CPU-B's JSON API is frozen for the length of a block transfer.
;
; Generated by gen_patterns.py. Edit that, not this.
G21
G90
"""

REEL_HEADER = """\
; all_{tag}.nc - every pattern in the set, {cycles} times over, at {speed} mm/s
;
; The reel. One cycle draws all {n} patterns in turn and takes about {t_one:.1f} s;
; {cycles} cycles is roughly {t_all:.0f} s, or {t_min:.0f} minutes, of uninterrupted
; scanning. Leave it running and every figure comes round again.
;
; Each pattern here is a LIGHTER version of its own file: fewer nested figures,
; a shallower fractal, and contours without the hatch on organic and gyroid.
; That is not a shortcut, it is the block limit. CPU-C buffers a whole block in
; PSRAM and LAYER_CAPACITY_BYTES is 4 MB; a reel of the full figures would be
; {full_mb:.1f} MB and would be refused outright with "layerTooLarge". For the
; measurement, run the individual file. For something to watch, run this.
;
; {marked:.0f} mm marked over {moves} moves per cycle. {bytes_mb:.2f} MB.
;
; GALVO ONLY -- no M610, no M600, no recoat. Pin the jump speed first:
;   {{"type":"command","commandType":"setGalvoSpeeds","jumpSpeed":20000,"target":"cpuc"}}
;
; Each cycle is its OWN M611 block: the reel starts scanning after one cycle's
; worth of transfer rather than {bytes_mb:.2f} MB, and Pause and Stop stay responsive.
;
; Generated by gen_patterns.py. Edit that, not this.
G21
G90
"""


def costs(prog, speed):
    """(travel, dwell) seconds for one pass.

    20 frames of dwell at the end of every marking move and 5 frames of
    beam-off travel at the start of the next, 10 us a frame.
    """
    return prog.marked / speed, prog.moves * 25 * 10e-6


def write(path, head, body, passes):
    """One M611 block per pass.

    Not cosmetic. CPU-B streams a galvo block with sendCPUCChunkAndWait(), which
    spins until each chunk is acked while the main loop does not run -- so its
    whole JSON API is frozen for the length of the transfer. As one 560 KB block,
    spiral_4k left CPU-B deaf for over 40 seconds: Pause and Stop were not
    refused during that, they were never read.

    A second M611 ends a block (CPU-B breaks on it in both the measuring and the
    streaming pass of streamGalvoBlockToCPUC), so a block per pass caps the deaf
    window at one pass -- tens of KB, well under a second -- and the mirrors
    start almost immediately instead of after the whole file.

    The cost is that it is serial, not overlapped: CPU-B waits for
    programComplete before streaming the next block, so there is a short gap
    between passes. Each M611 also sends a G4 P0 planner sync to grbl, which
    returns at once here because no block in these files moves the stage.
    """
    with open(path, "w") as f:
        f.write(head)
        for i in range(passes):
            if passes > 1:
                f.write(f"; ---- pass {i + 1}/{passes} ----\n")
            f.write("\n".join(body) + "\n")
    return os.path.getsize(path)


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "patterns")
    os.makedirs(out_dir, exist_ok=True)

    rows, over = [], []

    for name, (fn, doc) in PATTERNS.items():
        prog = fn()
        for speed, tag in SPEEDS:
            body = prog.lines(fresh_block=True, feed=speed * 60)
            t_mark, t_delay = costs(prog, speed)
            one = t_mark + t_delay
            head = HEADER.format(
                name=name, tag="_" + tag, speed=speed, doc=doc,
                marked=prog.marked, moves=prog.moves, paths=len(prog.paths),
                t_mark=t_mark, t_delay=t_delay,
                pct=100 * t_delay / one if one else 0, t_tot=one,
                passes=PASSES, t_all=one * PASSES)
            path = os.path.join(out_dir, f"{name}_{tag}.nc")
            size = write(path, head, body, PASSES)
            if size > BLOCK_WARN_BYTES:
                over.append((f"{name}_{tag}.nc", size))
            rows.append((f"{name}_{tag}.nc", size, prog.marked * PASSES,
                         one * PASSES, PASSES))

    # ── the reels ───────────────────────────────────────────────────────────
    reel = Prog(lite=True)
    full = 0
    for name, (fn, _doc) in PATTERNS.items():
        lp = fn(lite=True)
        reel.paths.extend(lp.paths)
        reel.marked += lp.marked
        reel.moves += lp.moves
        full += sum(len(l) + 1 for l in fn().lines())

    for speed, tag, cycles in REELS:
        body = reel.lines(fresh_block=True, feed=speed * 60)
        t_mark, t_delay = costs(reel, speed)
        one = t_mark + t_delay
        nbytes = sum(len(l) + 1 for l in body) * cycles
        head = REEL_HEADER.format(
            tag=tag, cycles=cycles, speed=speed, n=len(PATTERNS),
            t_one=one, t_all=one * cycles, t_min=one * cycles / 60,
            marked=reel.marked, moves=reel.moves,
            full_mb=full * cycles / 1e6, bytes_mb=nbytes / 1e6)
        path = os.path.join(out_dir, f"all_{tag}.nc")
        size = write(path, head, body, cycles)
        # The per-FILE check no longer applies to a reel: its blocks are per-cycle.
        rows.append((f"all_{tag}.nc", size, reel.marked * cycles,
                     one * cycles, cycles))

    # ── report ──────────────────────────────────────────────────────────────
    print(f"{len(rows)} files in {out_dir}\n")
    print(f"{'file':20s} {'bytes':>9s} {'marked m':>9s} {'run s':>8s} {'passes':>7s}")
    for r in rows:
        print(f"{r[0]:20s} {r[1]:9d} {r[2] / 1000:9.1f} {r[3]:8.1f} {r[4]:7d}")
    print(f"\ntotal {sum(r[1] for r in rows) / 1e6:.2f} MB, "
          f"largest {max(r[1] for r in rows) / 1e6:.2f} MB "
          f"(block limit {BLOCK_LIMIT_BYTES / 1e6:.1f} MB)")
    if over:
        print("\nOVER THE BUDGET -- CPU-C will refuse these:")
        for n, b in over:
            print(f"  {n:20s} {b / 1e6:.2f} MB")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
