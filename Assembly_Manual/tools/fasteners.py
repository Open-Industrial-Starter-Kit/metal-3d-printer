#!/usr/bin/env python3
"""Fastener geometry for the assembly manual.

The CAD model has no fasteners in it. The manual needs them: a panel with a
row of empty holes does not tell you what goes in the holes. These are built
from the standard's dimensions rather than taken from the model.

Everything is returned as (vertices, faces) in millimetres, pointing along +Z
with the head's underside at z = 0 and the shank running to -z. Call `place`
to put one on a hole.
"""

import numpy as np

# ISO 7380-1 button head socket cap screw: dk head diameter, k head height,
# s socket width across flats, t socket depth (nominal, from the standard).
ISO7380 = {
    "M3": dict(d=3.0, dk=5.7, k=1.65, s=2.0, t=1.04),
    "M4": dict(d=4.0, dk=7.6, k=2.20, s=2.5, t=1.30),
    "M5": dict(d=5.0, dk=9.5, k=2.75, s=3.0, t=1.56),
    "M6": dict(d=6.0, dk=10.5, k=3.30, s=4.0, t=2.08),
    "M8": dict(d=8.0, dk=14.0, k=4.40, s=5.0, t=2.60),
}

# DIN 316 wing screw: A across the wings, B wing height, C boss diameter.
DIN316 = {
    "M5": dict(d=5.0, A=28.0, B=11.0, C=10.0, boss=5.0),
    "M6": dict(d=6.0, A=32.0, B=12.5, C=12.0, boss=6.0),
    "M8": dict(d=8.0, A=40.0, B=16.0, C=15.0, boss=7.0),
}


def _ring(radius, z, n, phase=0.0):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False) + phase
    return np.c_[radius * np.cos(a), radius * np.sin(a), np.full(n, z)]


def _skin(lower, upper, base):
    """Triangles joining two rings of the same length, both starting at `base`."""
    n = len(lower)
    faces = []
    for i in range(n):
        j = (i + 1) % n
        a, b = base + i, base + j
        c, d = base + n + i, base + n + j
        faces += [[a, b, d], [a, d, c]]
    return faces


def _fan(ring_base, n, centre_index, flip=False):
    faces = []
    for i in range(n):
        j = (i + 1) % n
        tri = [centre_index, ring_base + i, ring_base + j]
        faces.append(tri[::-1] if flip else tri)
    return faces


def button_head(size="M6", length=12.0, segments=20):
    """ISO 7380 button head screw: domed head with a hex socket, plus shank."""
    spec = ISO7380[size]
    dk, k, s, t = spec["dk"], spec["k"], spec["s"], spec["t"]
    r_head, r_sock = dk / 2.0, s / np.sqrt(3.0)   # socket across corners / 2

    # Dome as a spherical cap through (r_head, 0) and (0, k).
    sphere_r = (k * k + r_head * r_head) / (2 * k)
    centre_z = k - sphere_r
    rings, zs = [], []
    steps = 6
    for i in range(steps + 1):
        rr = r_head * (1 - i / steps)
        rr = max(rr, r_sock)
        zz = centre_z + np.sqrt(max(sphere_r ** 2 - rr ** 2, 0.0))
        rings.append(rr)
        zs.append(zz)

    verts, faces = [], []
    base = 0
    for i in range(steps):
        lower = _ring(rings[i], zs[i], segments)
        upper = _ring(rings[i + 1], zs[i + 1], segments)
        verts += [lower, upper]
        faces += _skin(lower, upper, base)
        base += 2 * segments

    # Hex socket: rim at the dome top, floor t below it.
    top_z = zs[-1]
    rim = _ring(r_sock, top_z, 6, phase=np.pi / 6)
    floor = _ring(r_sock, top_z - t, 6, phase=np.pi / 6)
    verts += [rim, floor]
    faces += _skin(rim, floor, base)
    floor_base = base + 6
    verts.append(np.array([[0.0, 0.0, top_z - t]]))
    faces += _fan(floor_base, 6, floor_base + 6, flip=True)
    base = floor_base + 7

    # Shank, and the flat underside of the head around it.
    r_shank = spec["d"] / 2.0
    under_out = _ring(r_head, 0.0, segments)
    under_in = _ring(r_shank, 0.0, segments)
    verts += [under_out, under_in]
    faces += _skin(under_out, under_in, base)
    base += 2 * segments
    shank_top = _ring(r_shank, 0.0, segments)
    shank_bot = _ring(r_shank, -length, segments)
    verts += [shank_top, shank_bot]
    faces += _skin(shank_top, shank_bot, base)
    bot_base = base + segments
    verts.append(np.array([[0.0, 0.0, -length]]))
    faces += _fan(bot_base, segments, bot_base + segments)

    return np.vstack(verts), np.array(faces, dtype=np.int64)


def wing_screw(size="M6", length=14.0, segments=16):
    """DIN 316 wing (butterfly) screw: round boss and two flat wings."""
    spec = DIN316[size]
    A, B, C, boss_h = spec["A"], spec["B"], spec["C"], spec["boss"]
    r_boss, r_shank = C / 2.0, spec["d"] / 2.0

    verts, faces = [], []
    base = 0
    bottom = _ring(r_boss, 0.0, segments)
    top = _ring(r_boss, boss_h, segments)
    verts += [bottom, top]
    faces += _skin(bottom, top, base)
    base += 2 * segments
    verts.append(np.array([[0.0, 0.0, boss_h]]))
    faces += _fan(base - segments, segments, base)
    base += 1
    under_out = _ring(r_boss, 0.0, segments)
    under_in = _ring(r_shank, 0.0, segments)
    verts += [under_out, under_in]
    faces += _skin(under_out, under_in, base)
    base += 2 * segments

    # Two wings, mirrored: a plate that rises from the boss and leans outwards.
    half, thick = A / 2.0, 0.18 * C
    for sign in (1, -1):
        x0, x1 = sign * r_boss * 0.7, sign * half
        box = np.array([
            [x0, -thick, boss_h * 0.25], [x1, -thick * 0.6, boss_h * 0.9],
            [x1, -thick * 0.6, B], [x0, -thick, B * 0.75],
            [x0, thick, boss_h * 0.25], [x1, thick * 0.6, boss_h * 0.9],
            [x1, thick * 0.6, B], [x0, thick, B * 0.75],
        ])
        quads = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1),
                 (3, 2, 6, 7), (1, 5, 6, 2), (4, 0, 3, 7)]
        if sign < 0:
            quads = [q[::-1] for q in quads]
        verts.append(box)
        for q in quads:
            faces += [[base + q[0], base + q[1], base + q[2]],
                      [base + q[0], base + q[2], base + q[3]]]
        base += 8

    shank_top = _ring(r_shank, 0.0, segments)
    shank_bot = _ring(r_shank, -length, segments)
    verts += [shank_top, shank_bot]
    faces += _skin(shank_top, shank_bot, base)
    verts.append(np.array([[0.0, 0.0, -length]]))
    faces += _fan(base + segments, segments, base + 2 * segments)

    return np.vstack(verts), np.array(faces, dtype=np.int64)


def place(verts, origin, axis, scale=0.001):
    """Rotate +Z onto `axis`, move to `origin`, and convert mm to metres."""
    axis = np.asarray(axis, dtype=np.float64)
    axis = axis / np.linalg.norm(axis)
    z = np.array([0.0, 0.0, 1.0])
    v = np.cross(z, axis)
    c = float(np.dot(z, axis))
    if np.linalg.norm(v) < 1e-9:
        rot = np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    else:
        kmat = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        rot = np.eye(3) + kmat + kmat @ kmat * (1.0 / (1.0 + c))
    return (verts * scale) @ rot.T + np.asarray(origin, dtype=np.float64)


# --------------------------------------------------------------- placement
# The CAD has no holes either, so there is no pattern to read off the model
# (see README.md, 'What is in the model and what is not'). These two functions
# derive an indicative pattern from the panel itself: screws run round the
# edge of the sheet, on its outward face, at a pitch the text gives as the
# rule. Every position is tested against the panel's own triangles, so a screw
# never floats in a cutout or over a hole in the sheet.

def outer_faces(verts, faces, tol=0.0006, min_area=0.05, skip=()):
    """Flat faces of a solid that sit on its bounding box and look outwards.

    Yields (axis, sign, plane, mask). `skip` drops faces by (axis, sign) - the
    underside of the housing, for instance, which nobody ever sees.
    """
    lo, hi = verts.min(0), verts.max(0)
    tri = verts[faces]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    length = np.linalg.norm(cross, axis=1)
    area = length / 2.0
    normal = cross / np.maximum(length, 1e-12)[:, None]
    centre = tri.mean(1)
    for axis in range(3):
        for sign, plane in ((1, hi[axis]), (-1, lo[axis])):
            if (axis, sign) in skip:
                continue
            mask = ((np.abs(normal[:, axis]) > 0.98)
                    & (np.sign(normal[:, axis]) == sign)
                    & (np.abs(centre[:, axis] - plane) < tol))
            if area[mask].sum() >= min_area:
                yield axis, sign, plane, mask


def face_screws(verts, faces, axis, sign, plane, mask,
                inset=0.012, pitch=0.22, standoff=0.0002):
    """Screw positions round the edge of one face, as (origin, axis) pairs.

    The pitch is a maximum: the run is divided into whole steps no longer than
    it, so the screws come out evenly spaced and the corners always get one.
    """
    u, w = [i for i in range(3) if i != axis]
    tri = verts[faces[mask]][:, :, [u, w]]
    flat = tri.reshape(-1, 2)
    lo2, hi2 = flat.min(0), flat.max(0)

    def run(a, b):
        span = b - a
        if span <= 0:
            return np.array([(a + b) / 2.0])
        return np.linspace(a, b, max(2, int(np.ceil(span / pitch)) + 1))

    edge_u = run(lo2[0] + inset, hi2[0] - inset)
    edge_w = run(lo2[1] + inset, hi2[1] - inset)
    wanted = ([(x, edge_w[0]) for x in edge_u] + [(x, edge_w[-1]) for x in edge_u]
              + [(edge_u[0], y) for y in edge_w] + [(edge_u[-1], y) for y in edge_w])

    out = []
    seen = set()
    for point in wanted:
        tag = (round(point[0], 4), round(point[1], 4))
        if tag in seen or not _on_face(np.array(point), tri):
            continue
        seen.add(tag)
        origin = np.empty(3)
        origin[u], origin[w] = point
        origin[axis] = plane + sign * standoff
        direction = np.zeros(3)
        direction[axis] = sign
        out.append((origin, direction))
    return out


def _on_face(point, tri):
    """Is the 2D point inside any of these 2D triangles? (barycentric, vectorised)"""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    v0, v1, v2 = b - a, c - a, point - a
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    ok = np.abs(den) > 1e-12
    if not ok.any():
        return False
    s = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / np.where(ok, den, 1.0)
    t = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / np.where(ok, den, 1.0)
    return bool((ok & (s >= -1e-9) & (t >= -1e-9) & (s + t <= 1 + 1e-9)).any())


def studded(heads, builder, **kw):
    """One welded mesh from a screw at every (origin, axis) in `heads`."""
    verts, faces, offset = [], [], 0
    base_v, base_f = builder(**kw)
    for origin, axis in heads:
        verts.append(place(base_v, origin, axis))
        faces.append(base_f + offset)
        offset += len(base_v)
    if not verts:
        return None
    return np.vstack(verts), np.vstack(faces)
