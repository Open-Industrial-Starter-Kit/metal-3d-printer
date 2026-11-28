"""
slicer/test_preview.py
Checks on the toolpath preview.

Run with: python3 -m slicer.test_preview   (from slicer-control-app/)

A preview that lies is worse than none, because it is the last thing anyone
looks at before loading powder. The two things it could lie about are the
coordinate system -- a routed program carries two, and drawing them in one is
how field positions come to look like gantry positions -- and which moves are
part of the part.

The strongest check here is that both routes preview *identically*. They are
the same geometry reached two ways, so if retargeting is the pure offset it
claims to be, the scan paths must come back superimposable.
"""

import sys

from slicer import preview, retarget
from slicer.olos import slicers_shared_methods as ssm

CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


SETTINGS = {"visicut_style": True, "layer_height": 0.075}

SCAN = ("G92X0Y0\n"
        "M3\n"
        "; infill\n"
        "G0X38.0000Y38.0000S0\n"
        "G1X58.0000Y38.0000S55F2000\n"
        "G1X58.0000Y58.0000S55F2000\n"
        "G0X48.0000Y48.0000S0\n"
        "G1X50.0000Y50.0000S55F2000\n"
        "M5\n"
        "G1X0Y0F10000\n")


def two_layer():
    return (ssm.generate_init_block(SETTINGS)
            + SCAN
            + ssm.generate_routine_block(SETTINGS, 0.075)
            + SCAN)


@check
def test_both_routes_preview_the_same_part():
    """The invariant that matters. Retargeting claims to be an offset and never
    a scale, so the same part routed two ways must draw superimposably."""
    src = two_layer()
    a, ab, _ = preview.scan_segments(src, layer_height=0.075)
    b, bb, _ = preview.scan_segments(retarget.retarget(src), layer_height=0.075)
    assert len(a) == len(b), (len(a), len(b))
    for p, q in zip(a, b):
        for i in range(6):
            assert abs(p[i] - q[i]) < 1e-3, (p, q)
    for i in range(6):
        assert abs(ab[i] - bb[i]) < 1e-3, (ab, bb)


@check
def test_routed_coordinates_come_back_out_of_the_field():
    """Bed 0..96 is mapped to field 77..173 on the way in. A preview that drew
    the field numbers would put a part centred on a 96 mm bed at 125 mm."""
    routed = retarget.retarget(two_layer())
    _segs, bounds, _ = preview.scan_segments(routed, layer_height=0.075)
    assert 30.0 < bounds[0] < 60.0, f"X starts at {bounds[0]}, expected bed mm"
    assert bounds[3] < 96.0, f"X reaches {bounds[3]}, outside the bed"


@check
def test_stage_moves_are_left_out():
    """Parking and recoating are real motion but not the shape of the part.
    Drawn in, the recoater's throw to -405 mm frames the view around the
    machine and the part becomes a speck."""
    for src in (two_layer(), retarget.retarget(two_layer())):
        _segs, bounds, _ = preview.scan_segments(src, layer_height=0.075)
        assert bounds[0] >= -1.0, f"a stage move reached the preview: {bounds}"
        assert bounds[1] >= -1.0, bounds


@check
def test_the_gantry_park_is_not_drawn_as_a_scan():
    """The per-layer "G1 X0 Y0 F10000" is the gantry parking. Drawn, it is a
    long diagonal across every layer to the bed's corner -- which is exactly
    what the preview is meant to make obvious if it ever came back."""
    segs, _b, _s = preview.scan_segments(two_layer(), layer_height=0.075)
    for s in segs:
        assert not (abs(s[3]) < 1e-6 and abs(s[4]) < 1e-6), \
            f"a move to the work origin was drawn as a scan: {s}"


@check
def test_layers_are_stacked_and_counted():
    segs, bounds, stats = preview.scan_segments(two_layer(), layer_height=0.075)
    assert stats["layers"] == 2, stats
    assert abs(bounds[5] - 0.075) < 1e-9, bounds      # two layers, one step up
    assert len({s[2] for s in segs}) == 2, "layers were not separated in Z"


@check
def test_a_routed_programs_final_break_does_not_add_a_layer():
    """A routed program ends with an M600 closing its last scan, because the
    gantry parks after it. Counting breaks reports one layer more than was
    ever scanned."""
    routed = retarget.retarget(two_layer())
    # Counted through summarise(), not by searching the text: the generated
    # header comment names all three markers, so a raw count of "M600" finds
    # three in a two-break program.
    assert retarget.summarise(routed)["layer_breaks"] == 2, "fixture changed"
    _s, _b, stats = preview.scan_segments(routed, layer_height=0.075)
    assert stats["layers"] == 2, stats


@check
def test_marks_and_jumps_are_distinguished():
    """A jump carries S0 or is a G0; the canvas draws the two differently, and
    an operator reading a solid block of lines cannot see the scan strategy."""
    _s, _b, stats = preview.scan_segments(two_layer(), layer_height=0.075)
    assert stats["marks"] > 0 and stats["jumps"] > 0, stats
    assert stats["marks"] + stats["jumps"] == stats["segments"], stats


@check
def test_the_segment_ceiling_holds():
    """A tall part at 0.05 mm is millions of moves, and the canvas draws every
    one. Past the ceiling the parse stops and says so, rather than freezing the
    interface for a view nobody could read."""
    big = two_layer() * 40
    segs, _b, stats = preview.scan_segments(big, layer_height=0.075,
                                            max_segments=50)
    assert stats["truncated"] is True, stats
    assert len(segs) <= 50, len(segs)


@check
def test_an_empty_program_is_not_an_error():
    segs, bounds, stats = preview.scan_segments("")
    assert segs == [] and stats["layers"] == 0, (segs, stats)
    assert bounds == (0, 0, 0, 0, 0, 0)


@check
def test_segments_match_the_canvas_contract():
    """Gcode3DCanvas.set_parsed takes (x0,y0,z0,x1,y1,z1,is_rapid,line_index)
    and bounds as six numbers."""
    segs, bounds, _ = preview.scan_segments(two_layer(), layer_height=0.075)
    assert len(bounds) == 6 and all(isinstance(v, float) for v in bounds)
    for s in segs:
        assert len(s) == 8, s
        assert isinstance(s[6], bool), s
        assert isinstance(s[7], int), s


def main():
    failures = 0
    for fn in CHECKS:
        try:
            fn()
        except Exception as exc:
            failures += 1
            print(f"FAIL  {fn.__name__}: {exc}")
        else:
            print(f"ok    {fn.__name__}")
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
