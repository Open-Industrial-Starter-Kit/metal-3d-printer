"""
slicer/transform.py
Scaling, mirroring and rotating a model before it is sliced.

The interface needs this for the object-manipulation panel beside the 3D view --
scale a part to fit the field, mirror one the optics flip, lay one on its side --
and the engine needs the result to be the thing it actually slices. Those are the
same transform, applied twice: once to the triangles the viewer draws, once to a
file PrusaSlicer reads.

**Why a baked file and not CLI flags.** The engine shells out to PrusaSlicer with
a path (``PrusaSlicer.slice_model`` -> ``--export-sla <file>``), and that CLI does
have ``--scale`` and ``--rotate``. It has **no mirror flag at all**, which is the
one transform a laser machine most needs, so some geometry would have to be
rewritten regardless. Worse, ``model_size`` is passed to the engine *separately*
from the file (see ``job.slice_model``) and sets the mask's physical scale -- so
flags would leave two descriptions of one part to keep in step, and
``slicer/model.py`` already warns what a wrong footprint does: it scales every
output coordinate silently. Baking collapses both problems. There is one file,
it is measured the same way an untouched file is measured, and nothing has to
agree with anything.

The cost is that **only STL can be transformed.** 3MF, OBJ and AMF reach this
pipeline without triangles -- ``model.load`` measures them by asking PrusaSlicer
and returns no mesh -- so there is nothing here to transform and nothing to
write. The interface disables the panel for those, which is honest: they have no
3D preview either, so there would be nothing to see it act on.

**Mirroring flips triangle winding, and that is not cosmetic.** Mirroring an odd
number of axes reverses handedness, so every facet's normal ends up pointing
into the solid. PrusaSlicer decides inside from outside by those normals, and
hollowing or supports on an inside-out mesh go wrong in ways that look like a
slicer bug rather than a bad input. :func:`apply` reverses the vertex order of
every triangle when the matrix determinant is negative, which restores
outward normals. The STL writer then computes each normal from the corrected
winding rather than writing zeros -- PrusaSlicer refuses an all-zero-normal STL,
inconsistently and by geometry, so zeros are not a safe shortcut here.

Rotation is applied about the mesh's own bounding-box centre, so a part turns in
place instead of swinging away from where the operator last saw it. The order is
fixed: scale, then mirror, then rotate X, Y, Z. Any order is arbitrary; this one
is written down so the viewer and the baked file can never disagree about it.
"""

import math
import os
import struct

import numpy as np


#: Axis order everywhere in this module, for the per-axis tuples.
AXES = ("X", "Y", "Z")


class Transform:
    """Scale, mirror and rotation to apply to a model.

    ``scale`` is a per-axis multiplier (1.0 = unchanged), ``mirror`` three
    booleans, ``rotate`` three angles in degrees applied X then Y then Z.
    """

    __slots__ = ("scale", "mirror", "rotate")

    def __init__(self, scale=(1.0, 1.0, 1.0), mirror=(False, False, False),
                 rotate=(0.0, 0.0, 0.0)):
        self.scale = tuple(float(s) for s in scale)
        self.mirror = tuple(bool(m) for m in mirror)
        self.rotate = tuple(float(r) for r in rotate)
        if len(self.scale) != 3 or len(self.mirror) != 3 or len(self.rotate) != 3:
            raise ValueError("scale, mirror and rotate are per-axis triples")
        if any(s == 0.0 for s in self.scale):
            raise ValueError("a scale of zero would collapse the model")

    # ── identity ────────────────────────────────────────────────────────────

    @property
    def is_identity(self):
        """True when applying this would change nothing.

        The slice path checks this to skip baking entirely, so an operator who
        never touches the panel slices exactly the file they opened -- same
        bytes, same measurement, no temporary copy.
        """
        return (self.scale == (1.0, 1.0, 1.0)
                and self.mirror == (False, False, False)
                and all(r % 360.0 == 0.0 for r in self.rotate))

    def __eq__(self, other):
        if not isinstance(other, Transform):
            return NotImplemented
        return (self.scale == other.scale and self.mirror == other.mirror
                and self.rotate == other.rotate)

    def __repr__(self):
        return (f"Transform(scale={self.scale}, mirror={self.mirror}, "
                f"rotate={self.rotate})")

    # ── description, for the interface ──────────────────────────────────────

    def summary(self):
        """One short line naming what is set, or ``""`` for an identity.

        The panel shows this next to the model name so a transform cannot be
        left on by accident and then forgotten -- the file name alone would
        look identical.
        """
        bits = []
        if self.scale != (1.0, 1.0, 1.0):
            if self.scale[0] == self.scale[1] == self.scale[2]:
                bits.append(f"scale {self.scale[0] * 100:g}%")
            else:
                bits.append("scale " + "/".join(
                    f"{s * 100:g}%" for s in self.scale))
        on = [a for a, m in zip(AXES, self.mirror) if m]
        if on:
            bits.append("mirror " + "".join(on))
        rot = [f"{a}{r:g}°" for a, r in zip(AXES, self.rotate)
               if r % 360.0 != 0.0]
        if rot:
            bits.append("rotate " + " ".join(rot))
        return ", ".join(bits)

    # ── the matrix ──────────────────────────────────────────────────────────

    def matrix(self):
        """The 3x3 linear part, as ``R_z @ R_y @ R_x @ M @ S``."""
        s = np.diag(np.array(self.scale, dtype=np.float64))
        m = np.diag(np.array([-1.0 if f else 1.0 for f in self.mirror],
                             dtype=np.float64))
        out = m @ s
        for axis, deg in enumerate(self.rotate):
            if deg % 360.0 == 0.0:
                continue
            out = _rotation(axis, deg) @ out
        return out

    # ── application ─────────────────────────────────────────────────────────

    def apply(self, vertices, triangles):
        """Return ``(vertices, triangles)`` with this transform applied.

        Rotation is about the bounding-box centre of ``vertices``. Triangle
        winding is reversed when the transform is handedness-reversing, so the
        result still has outward normals -- see the module docstring.
        """
        v = np.asarray(vertices, dtype=np.float64)
        if v.ndim != 2 or v.shape[1] != 3:
            raise ValueError("vertices must be an (n, 3) array")
        t = np.asarray(triangles, dtype=np.int32)

        if self.is_identity:
            return (np.asarray(vertices, dtype=np.float32).copy(), t.copy())

        mat = self.matrix()

        # About the bbox centre, not the origin: a part should turn where it
        # stands. Scaling and mirroring are centred the same way for the same
        # reason -- a mirror about the origin would also translate the part by
        # twice its offset from it, which reads as the model jumping.
        centre = (v.min(axis=0) + v.max(axis=0)) / 2.0
        out = (v - centre) @ mat.T + centre

        if np.linalg.det(mat) < 0:
            t = t[:, ::-1].copy()

        return out.astype(np.float32), t


def _rotation(axis, degrees):
    """Right-handed rotation matrix about ``axis`` (0=X, 1=Y, 2=Z)."""
    r = math.radians(degrees)
    c, s = math.cos(r), math.sin(r)
    if axis == 0:
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)
    if axis == 1:
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


#: Identity, for defaults and comparisons.
IDENTITY = Transform()


# ──────────────────────────────────────────────────────────────────────────────
# Writing the baked file
# ──────────────────────────────────────────────────────────────────────────────

def face_normals(vertices, triangles):
    """Unit normals per triangle, zero-length faces left as zero vectors.

    Degenerate facets are left at zero rather than dropped: dropping them
    changes the triangle count, and a count that does not match what the
    operator was shown is a worse surprise than a facet PrusaSlicer will
    ignore anyway. They are rare and come from the source file, not from here.
    """
    v = np.asarray(vertices, dtype=np.float64)
    t = np.asarray(triangles, dtype=np.int32)
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    n = np.cross(b - a, c - a)
    length = np.linalg.norm(n, axis=1, keepdims=True)
    return np.divide(n, length, out=np.zeros_like(n), where=length > 0)


def write_stl(path, vertices, triangles, header=b"OISK transformed"):
    """Write a binary STL. Normals are computed, never zeroed.

    PrusaSlicer refuses an STL whose facet normals are all zero -- by geometry
    and not consistently, so it cannot be relied on to tolerate them (see
    ``slicer/README.md``). Computing them from the winding this module has
    already corrected costs one cross product per facet.
    """
    v = np.asarray(vertices, dtype=np.float64)
    t = np.asarray(triangles, dtype=np.int32)
    if len(t) == 0:
        raise ValueError("refusing to write an STL with no triangles")

    normals = face_normals(v, t)
    tri_v = v[t]                                   # (n, 3, 3)

    # One structured buffer, written in a single call. A per-facet
    # struct.pack loop is about forty times slower, which matters: this runs
    # on every edit of the transform panel that triggers a re-slice, on
    # meshes that routinely have a few hundred thousand facets.
    rec = np.zeros(len(t), dtype=np.dtype([
        ("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")]))
    rec["n"] = normals
    rec["v"] = tri_v

    head = (header + b" " * 80)[:80]
    with open(path, "wb") as f:
        f.write(head)
        f.write(struct.pack("<I", len(t)))
        f.write(rec.tobytes())
    return path


def bake(src_path, dst_path, transform):
    """Apply ``transform`` to the STL at ``src_path``, writing ``dst_path``.

    Returns ``dst_path``. Raises :class:`slicer.model.ModelError` if the source
    cannot be read as an STL, which is the only format this can do -- see the
    module docstring on why.
    """
    from .model import read_stl                 # local: model imports nothing heavy

    verts, tris = read_stl(src_path)
    out_v, out_t = transform.apply(verts, tris)
    os.makedirs(os.path.dirname(os.path.abspath(dst_path)), exist_ok=True)
    name = os.path.basename(src_path).encode("ascii", "replace")[:48]
    return write_stl(dst_path, out_v, out_t, header=b"OISK " + name)


def can_transform(path):
    """True if ``path`` is a format this module can bake.

    STL only. The interface uses this to enable the panel, so that a control
    that cannot reach the slicer is never offered.
    """
    from .model import NATIVE_EXTENSIONS
    return os.path.splitext(path)[1].lower() in NATIVE_EXTENSIONS
