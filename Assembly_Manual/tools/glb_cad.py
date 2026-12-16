#!/usr/bin/env python3
"""Read a GLB produced from the STEP model, write the manual's GLB.

The reader is deliberately narrow: it understands the subset of glTF 2.0 that
cascadio/OpenCASCADE emits for a STEP assembly - a node tree with TRS or matrix
transforms, meshes of indexed triangle primitives with POSITION and NORMAL.
That is all the CAD export contains.

The writer emits positions and indices only. Nothing in the manual is lit:
every material the app assigns is a MeshBasicMaterial and the shape is read
from the edge lines that three.js derives from the triangles, so normals would
be bytes nobody looks at.
"""

import json
import struct

import numpy as np

JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
MAGIC = 0x46546C67

COMPONENT = {5120: "<i1", 5121: "<u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


# --------------------------------------------------------------------- read
class CadGlb:
    def __init__(self, path):
        with open(path, "rb") as fh:
            magic, _version, total = struct.unpack("<III", fh.read(12))
            if magic != MAGIC:
                raise ValueError(f"{path} is not a GLB")
            self.json = None
            self.bin = b""
            while fh.tell() < total:
                length, kind = struct.unpack("<II", fh.read(8))
                payload = fh.read(length)
                if kind == JSON_CHUNK:
                    self.json = json.loads(payload.decode("utf-8"))
                elif kind == BIN_CHUNK:
                    self.bin = payload
        self.nodes = self.json["nodes"]
        self.meshes = self.json.get("meshes", [])

    def accessor(self, index):
        acc = self.json["accessors"][index]
        view = self.json["bufferViews"][acc["bufferView"]]
        offset = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ncomp = NCOMP[acc["type"]]
        dtype = np.dtype(COMPONENT[acc["componentType"]])
        if view.get("byteStride") not in (None, ncomp * dtype.itemsize):
            raise ValueError("interleaved accessors are not supported")
        flat = np.frombuffer(self.bin, dtype=dtype, count=acc["count"] * ncomp, offset=offset)
        return flat.reshape(acc["count"], ncomp) if ncomp > 1 else flat

    @staticmethod
    def _local(node):
        if "matrix" in node:  # glTF stores matrices column-major
            return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
        m = np.eye(4)
        if "scale" in node:
            m[:3, :3] = m[:3, :3] @ np.diag(node["scale"])
        if "rotation" in node:
            x, y, z, w = node["rotation"]
            m[:3, :3] = np.array([
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ]) @ m[:3, :3]
        if "translation" in node:
            m[:3, 3] = node["translation"]
        return m

    def mesh_nodes(self):
        """(path, world matrix, node index) for every node that carries a mesh.

        The path is the chain of CAD names below the root, joined by ' / ' -
        the only identifier that survives a change of tessellation tolerance,
        which node indices do not.
        """
        found = []

        def walk(index, parent, path):
            node = self.nodes[index]
            world = parent @ self._local(node)
            here = path + [node.get("name", "?")]
            if "mesh" in node:
                found.append((" / ".join(here[1:]), world, index))
            for child in node.get("children", []):
                walk(child, world, here)

        for root in self.json["scenes"][self.json.get("scene", 0)]["nodes"]:
            walk(root, np.eye(4), [])
        return found

    def triangles(self, node_index, world):
        """World-space (vertices, faces) of one mesh node, vertices welded."""
        mesh = self.meshes[self.nodes[node_index]["mesh"]]
        verts, faces, offset = [], [], 0
        for prim in mesh["primitives"]:
            if prim.get("mode", 4) != 4:
                continue
            pos = self.accessor(prim["attributes"]["POSITION"]).astype(np.float64)
            if "indices" in prim:
                idx = self.accessor(prim["indices"]).astype(np.int64).reshape(-1, 3)
            else:
                idx = np.arange(len(pos), dtype=np.int64).reshape(-1, 3)
            pos = (world @ np.c_[pos, np.ones(len(pos))].T).T[:, :3]
            verts.append(pos)
            faces.append(idx + offset)
            offset += len(pos)
        if not verts:
            return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
        return weld(np.vstack(verts), np.vstack(faces))


def weld(verts, faces, places=6):
    """Merge coincident vertices and drop the triangles that collapse."""
    uniq, inverse = np.unique(np.round(verts, places), axis=0, return_inverse=True)
    faces = inverse.reshape(-1)[faces.reshape(-1)].reshape(-1, 3)
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    return uniq, faces[keep]


def split_components(verts, faces):
    """Break a welded mesh into its connected solids, largest first.

    STEP assemblies that were merged on export come out of the converter as one
    unnamed mesh per sub-assembly. The solids inside it never share a vertex,
    so edge connectivity recovers them exactly - this is what turns the
    machine's '=>[0:1:1:660]' blob back into profiles, brackets and panels.
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    if len(faces) == 0:
        return []
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    graph = coo_matrix(
        (np.ones(len(edges), dtype=np.int8), (edges[:, 0], edges[:, 1])),
        shape=(len(verts), len(verts)),
    )
    _count, label = connected_components(graph, directed=False)
    per_face = label[faces[:, 0]]
    out = []
    for comp in np.unique(per_face):
        sel = faces[per_face == comp]
        used = np.unique(sel)
        remap = np.full(len(verts), -1, np.int64)
        remap[used] = np.arange(len(used))
        out.append((verts[used], remap[sel]))
    out.sort(key=lambda vf: -len(vf[1]))
    return out


# -------------------------------------------------------------------- write
class GlbWriter:
    """Collects meshes and nodes, then serialises one GLB.

    Vertices are written as float32 positions; indices as uint16, which means a
    mesh is cut into chunks of at most 65535 vertices. That cut is also what
    makes a part load as a three.js Group: GLTFLoader returns a Group for a
    mesh with more than one primitive and a bare Mesh for a single one, and the
    manual's step detection relies on the difference.
    """

    MAX_VERTS = 65535

    def __init__(self, generator):
        self.generator = generator
        self.blobs = []
        self.byte_length = 0
        self.accessors = []
        self.views = []
        self.meshes = []
        self.nodes = []

    def _view(self, data, target):
        pad = (-len(data)) % 4
        self.views.append({
            "buffer": 0,
            "byteOffset": self.byte_length,
            "byteLength": len(data),
            "target": target,
        })
        self.blobs.append(data + b"\x00" * pad)
        self.byte_length += len(data) + pad
        return len(self.views) - 1

    def add_mesh(self, name, verts, faces, min_primitives=1):
        """Add a mesh and return its index, or None if there is nothing to add."""
        if len(faces) == 0:
            return None
        chunks = _chunk(verts, faces, self.MAX_VERTS)
        if len(chunks) < min_primitives:
            chunks = _halve(chunks, min_primitives)
        prims = []
        for cverts, cfaces in chunks:
            pos = cverts.astype("<f4").tobytes()
            idx = cfaces.astype("<u2").reshape(-1).tobytes()
            pos_view = self._view(pos, 34962)
            idx_view = self._view(idx, 34963)
            self.accessors.append({
                "bufferView": pos_view, "componentType": 5126, "count": len(cverts),
                "type": "VEC3",
                "min": np.round(cverts.min(0), 6).tolist(),
                "max": np.round(cverts.max(0), 6).tolist(),
            })
            self.accessors.append({
                "bufferView": idx_view, "componentType": 5123,
                "count": int(cfaces.size), "type": "SCALAR",
            })
            prims.append({
                "attributes": {"POSITION": len(self.accessors) - 2},
                "indices": len(self.accessors) - 1,
                "material": 0,
            })
        self.meshes.append({"name": name, "primitives": prims})
        return len(self.meshes) - 1

    def add_node(self, node):
        self.nodes.append(node)
        return len(self.nodes) - 1

    def write(self, path, scene_nodes):
        gltf = {
            "asset": {"version": "2.0", "generator": self.generator},
            "scene": 0,
            "scenes": [{"name": "Scene", "nodes": scene_nodes}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": [{"name": "machine", "pbrMetallicRoughness": {
                "baseColorFactor": [0.95, 0.95, 0.95, 1.0],
                "metallicFactor": 0.0, "roughnessFactor": 1.0}}],
            "accessors": self.accessors,
            "bufferViews": self.views,
            "buffers": [{"byteLength": self.byte_length}],
        }
        js = json.dumps(gltf, separators=(",", ":")).encode()
        js += b" " * ((-len(js)) % 4)
        blob = b"".join(self.blobs)
        total = 12 + 8 + len(js) + 8 + len(blob)
        with open(path, "wb") as fh:
            fh.write(struct.pack("<III", MAGIC, 2, total))
            fh.write(struct.pack("<II", len(js), JSON_CHUNK) + js)
            fh.write(struct.pack("<II", len(blob), BIN_CHUNK) + blob)
        return total


def _chunk(verts, faces, limit):
    """Cut a mesh into pieces of at most `limit` vertices, for uint16 indices."""
    if len(verts) <= limit:
        return [(verts, faces)]
    out = []
    step = max(limit // 3, 1)
    for start in range(0, len(faces), step):
        sel = faces[start:start + step]
        used = np.unique(sel)
        remap = np.full(len(verts), -1, np.int64)
        remap[used] = np.arange(len(used))
        out.append((verts[used], remap[sel]))
    return out


def _halve(chunks, wanted):
    """Split chunks by triangle until there are `wanted` of them.

    Each half keeps only the vertices its own triangles use, so splitting a
    part to make three.js see a Group does not write the vertex buffer twice.
    """
    out = list(chunks)
    while len(out) < wanted:
        biggest = max(range(len(out)), key=lambda i: len(out[i][1]))
        verts, faces = out.pop(biggest)
        if len(faces) < 2:
            out.insert(biggest, (verts, faces))
            break
        half = len(faces) // 2
        for part in (faces[:half], faces[half:]):
            used = np.unique(part)
            remap = np.full(len(verts), -1, np.int64)
            remap[used] = np.arange(len(used))
            out.append((verts[used], remap[part]))
    return out


# --------------------------------------------------------------------- holes
def find_holes(verts, faces, radius=(0.0025, 0.0040), min_facets=5,
               roundness=0.12, coverage=0.75):
    """Circular through-holes in a welded solid, as (centre, axis, radius).

    The CAD carries no fasteners, so the manual has to put them there, and the
    machine's own holes would be the place. There are none: run over the whole
    Frame and Housing branch this finds three, all on the galvo plate and the
    door handle, and the panels have not one. That is why build_model.py puts
    the screws on a pattern derived from the sheets instead. A hole is found
    as a run of triangles that curve into each other - adjacent faces whose
    normals differ by a little but not by a corner's worth - which is the wall
    of a cylinder and nothing else in a sheet-metal part. The run is then
    fitted: the axis is the direction its normals are all perpendicular to, and
    the rest is a least-squares circle in the plane across that axis.

    `radius` is the half-diameter range to keep, in metres. `roundness` is the
    largest radial scatter allowed, as a fraction of the radius, and `coverage`
    the share of a full turn the wall has to span, which is what rejects an
    edge fillet and a corner radius.
    """
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    if len(faces) < min_facets:
        return []
    tri = verts[faces]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    good = lengths > 1e-12
    normals[good] /= lengths[good, None]

    # triangle pairs that share an edge
    edges = np.sort(np.stack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], 1)
                    .reshape(-1, 2), axis=1)
    owner = np.repeat(np.arange(len(faces)), 3)
    order = np.lexsort((edges[:, 1], edges[:, 0]))
    edges, owner = edges[order], owner[order]
    same = np.all(edges[1:] == edges[:-1], axis=1)
    left, right = owner[:-1][same], owner[1:][same]

    # keep the pairs that curve: not flat, not a corner
    cos = np.abs(np.sum(normals[left] * normals[right], axis=1)).clip(-1, 1)
    angle = np.arccos(cos)
    curving = (angle > np.deg2rad(4)) & (angle < np.deg2rad(75))
    left, right = left[curving], right[curving]
    if not len(left):
        return []

    graph = coo_matrix((np.ones(len(left), dtype=np.int8), (left, right)),
                       shape=(len(faces), len(faces)))
    count, label = connected_components(graph, directed=False)

    out = []
    for group in range(count):
        picked = np.flatnonzero(label == group)
        if len(picked) < min_facets:
            continue
        axis = _thin_direction(normals[picked])
        pts = np.unique(faces[picked].reshape(-1))
        pts = verts[pts]
        centre, r, scatter = _fit_circle(pts, axis)
        if not (radius[0] <= r <= radius[1]) or scatter > roundness * r:
            continue
        local = pts - centre
        u, v = _frame(axis)
        turn = np.sort(np.arctan2(local @ v, local @ u))
        gaps = np.diff(np.r_[turn, turn[0] + 2 * np.pi])
        if (2 * np.pi - gaps.max()) / (2 * np.pi) < coverage:
            continue
        out.append((centre, axis, r))
    return out


def _thin_direction(normals):
    """The direction every one of these normals is perpendicular to."""
    import numpy as np
    _w, vectors = np.linalg.eigh(normals.T @ normals)
    axis = vectors[:, 0]
    return axis / np.linalg.norm(axis)


def _frame(axis):
    import numpy as np
    other = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(axis, other)
    u /= np.linalg.norm(u)
    return u, np.cross(axis, u)


def _fit_circle(pts, axis):
    """Least-squares circle across `axis`; returns centre, radius, scatter."""
    import numpy as np
    u, v = _frame(axis)
    mid = pts.mean(0)
    x, y = (pts - mid) @ u, (pts - mid) @ v
    a = np.c_[x, y, np.ones(len(x))]
    b = x ** 2 + y ** 2
    sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    r = np.sqrt(max(sol[2] + cx ** 2 + cy ** 2, 0.0))
    scatter = float(np.std(np.hypot(x - cx, y - cy) - r))
    return mid + cx * u + cy * v, float(r), scatter
