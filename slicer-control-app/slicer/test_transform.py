"""
slicer/test_transform.py
What the transform must get right, as a runnable check.

Run directly (``python3 slicer/test_transform.py``) or under pytest. Direct
running is deliberate: this repo has no pytest installed on the bench machine,
and a test that cannot be run there is not a test.

The three that matter beyond arithmetic:

* a mirror must reverse triangle winding, or the mesh is inside out;
* a baked STL must re-read to the same mesh, because the engine reads the file
  and not our arrays;
* the footprint ``job`` hands the engine must come from the baked file, since
  that is the one thing a wrong transform could corrupt silently.
"""

import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from slicer import transform as tf
from slicer.model import read_stl, load


# A unit cube at the origin, 12 facets, outward normals.
_CUBE_V = np.array([
    [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
    [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1],
], dtype=np.float32)
_CUBE_T = np.array([
    [0, 2, 1], [0, 3, 2],        # bottom  (-Z)
    [4, 5, 6], [4, 6, 7],        # top     (+Z)
    [0, 1, 5], [0, 5, 4],        # front   (-Y)
    [2, 3, 7], [2, 7, 6],        # back    (+Y)
    [1, 2, 6], [1, 6, 5],        # right   (+X)
    [0, 4, 7], [0, 7, 3],        # left    (-X)
], dtype=np.int32)


def _span(v):
    return (np.asarray(v).max(axis=0) - np.asarray(v).min(axis=0))


def _signed_volume(v, t):
    """Six times the signed volume. Positive for outward-facing winding."""
    v = np.asarray(v, dtype=np.float64)
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    return float(np.sum(np.einsum("ij,ij->i", a, np.cross(b, c))))


def test_identity_changes_nothing():
    t = tf.Transform()
    assert t.is_identity
    v, tri = t.apply(_CUBE_V, _CUBE_T)
    assert np.allclose(v, _CUBE_V)
    assert np.array_equal(tri, _CUBE_T)
    assert t.summary() == ""


def test_full_turn_is_still_identity():
    # 360 degrees is a no-op, and must be recognised as one so the slice path
    # does not bake a pointless copy of the file.
    assert tf.Transform(rotate=(0.0, 0.0, 360.0)).is_identity
    assert not tf.Transform(rotate=(0.0, 0.0, 90.0)).is_identity


def test_zero_scale_refused():
    try:
        tf.Transform(scale=(1.0, 0.0, 1.0))
    except ValueError:
        return
    raise AssertionError("a zero scale should be refused")


def test_uniform_scale_scales_the_span():
    v, _ = tf.Transform(scale=(2.0, 2.0, 2.0)).apply(_CUBE_V, _CUBE_T)
    assert np.allclose(_span(v), [2, 2, 2]), _span(v)


def test_per_axis_scale():
    v, _ = tf.Transform(scale=(3.0, 1.0, 0.5)).apply(_CUBE_V, _CUBE_T)
    assert np.allclose(_span(v), [3, 1, 0.5]), _span(v)


def test_rotation_is_about_the_centre_not_the_origin():
    # A 90 degree Z turn of a centred cube leaves its centre where it was.
    # Rotating about the origin instead would move it to (-0.5, 0.5).
    v, _ = tf.Transform(rotate=(0.0, 0.0, 90.0)).apply(_CUBE_V, _CUBE_T)
    centre = (v.min(axis=0) + v.max(axis=0)) / 2.0
    assert np.allclose(centre, [0.5, 0.5, 0.5], atol=1e-5), centre


def test_rotate_90_about_x_swaps_y_and_z_extent():
    v, _ = tf.Transform(scale=(1.0, 4.0, 1.0),
                        rotate=(90.0, 0.0, 0.0)).apply(_CUBE_V, _CUBE_T)
    assert np.allclose(_span(v), [1, 1, 4], atol=1e-5), _span(v)


def test_mirror_reverses_winding():
    # The cube's winding is outward, so its signed volume is positive. A single
    # mirror must leave it positive: if the winding were not reversed the mesh
    # would be inside out and PrusaSlicer's inside/outside test would invert.
    assert _signed_volume(_CUBE_V, _CUBE_T) > 0

    v, t = tf.Transform(mirror=(True, False, False)).apply(_CUBE_V, _CUBE_T)
    assert not np.array_equal(t, _CUBE_T), "winding was not reversed"
    assert _signed_volume(v, t) > 0, "mirrored mesh is inside out"


def test_two_mirrors_keep_winding():
    # Two mirrors are a rotation: handedness is preserved, so the winding must
    # NOT be touched. Reversing it here would be the same bug in reverse.
    v, t = tf.Transform(mirror=(True, True, False)).apply(_CUBE_V, _CUBE_T)
    assert np.array_equal(t, _CUBE_T), "winding reversed when it should not be"
    assert _signed_volume(v, t) > 0


def test_three_mirrors_reverse_winding():
    v, t = tf.Transform(mirror=(True, True, True)).apply(_CUBE_V, _CUBE_T)
    assert not np.array_equal(t, _CUBE_T)
    assert _signed_volume(v, t) > 0


def test_normals_are_never_all_zero():
    # PrusaSlicer refuses an STL whose normals are all zero, so this is the
    # property that keeps a baked file sliceable.
    n = tf.face_normals(_CUBE_V, _CUBE_T)
    assert n.shape == (12, 3)
    assert np.all(np.linalg.norm(n, axis=1) > 0.9)


def test_write_then_read_round_trips():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "cube.stl")
        tf.write_stl(p, _CUBE_V, _CUBE_T)
        v, t = read_stl(p)
        # STL carries no vertex sharing, so compare the triangle soup.
        assert len(t) == len(_CUBE_T)
        assert np.allclose(np.sort(_span(v)), np.sort(_span(_CUBE_V)), atol=1e-5)
        assert abs(_signed_volume(v, t) - _signed_volume(_CUBE_V, _CUBE_T)) < 1e-4


def test_bake_scales_what_the_engine_will_measure():
    # The whole point: job.slice_model measures the BAKED file, so the footprint
    # the engine is told must follow the transform.
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "src.stl")
        tf.write_stl(src, _CUBE_V * np.float32(10.0), _CUBE_T)
        before = load(src).size
        assert np.allclose([before.x, before.y, before.z], [10, 10, 10], atol=1e-4)

        dst = os.path.join(d, "baked.stl")
        tf.bake(src, dst, tf.Transform(scale=(2.0, 0.5, 1.0)))
        after = load(dst).size
        assert np.allclose([after.x, after.y, after.z], [20, 5, 10], atol=1e-3), \
            (after.x, after.y, after.z)


def test_bake_of_a_mirror_stays_solid():
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "src.stl")
        tf.write_stl(src, _CUBE_V * np.float32(5.0), _CUBE_T)
        dst = os.path.join(d, "baked.stl")
        tf.bake(src, dst, tf.Transform(mirror=(False, True, False)))
        v, t = read_stl(dst)
        assert _signed_volume(v, t) > 0, "baked mirror is inside out"


def test_can_transform_is_stl_only():
    assert tf.can_transform("/x/y/part.stl")
    assert tf.can_transform("/x/y/PART.STL")
    assert not tf.can_transform("/x/y/part.3mf")
    assert not tf.can_transform("/x/y/part.obj")


def test_summary_reads_like_a_label():
    assert tf.Transform(scale=(2.0, 2.0, 2.0)).summary() == "scale 200%"
    assert tf.Transform(scale=(2.0, 1.0, 1.0)).summary() == "scale 200%/100%/100%"
    assert tf.Transform(mirror=(True, False, True)).summary() == "mirror XZ"
    assert tf.Transform(rotate=(0.0, 0.0, 45.0)).summary() == "rotate Z45°"
    both = tf.Transform(scale=(0.5, 0.5, 0.5), mirror=(False, True, False))
    assert both.summary() == "scale 50%, mirror Y"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"  ok   {fn.__name__}")
        except Exception as e:                                  # noqa: BLE001
            failed += 1
            print(f"  FAIL {fn.__name__}: {e}")
    print(f"\n{len(fns) - failed}/{len(fns)} passed")
    sys.exit(1 if failed else 0)
