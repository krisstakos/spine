"""Build physical-space masters and a separate four-layer viewer export."""

import argparse
import hashlib
import json
import os
import sys
from base64 import b64decode
from pathlib import Path

import nibabel as nib
import numpy as np
import trimesh as tm
from meshlib import mrmeshnumpy as mrnp
from meshlib import mrmeshpy as mr
from nibabel.affines import apply_affine
from scipy import ndimage as ndi
from skimage.measure import marching_cubes
from workspace import Rejected, check, new_run

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import convert_labels as codec

encode = codec.encode
NAMES = ("bone", "disc", "canal", "cord")


def measure(mesh):
    edges = np.bincount(mesh.edges_unique_inverse.ravel())
    obj = mrnp.meshFromFacesVerts(mesh.faces.astype("int32"), mesh.vertices.astype("float32"))
    check(obj.topology.numValidFaces() == len(mesh.faces), "Topology changed on import")
    stats = dict(
        faces=len(mesh.faces),
        components=int(mesh.body_count),
        boundary_loops=int(obj.topology.findNumHoles()),
        open_edges=int((edges == 1).sum()),
        nonmanifold=int((edges > 2).sum()),
        inverted_winding=not mesh.is_winding_consistent,
        crossing_faces=int(mr.findSelfCollidingTrianglesBS(obj).count()),
    )
    return stats, obj


def extract(field, origin, matrix, level=0.5):
    # The binary master uses the classic case table to keep diagonal
    # foreground voxels separate. Check each resulting surface explicitly.
    v, f, _, _ = marching_cubes(
        field, level, method="lorensen", allow_degenerate=False, gradient_direction="ascent"
    )
    mesh = tm.Trimesh(apply_affine(matrix, v + origin), f, process=False)
    if np.linalg.det(matrix[:3, :3]) < 0:
        mesh.invert()
    # Do not fill holes at scan borders or reverse the boundary of cavities.
    return mesh


def part(mask, matrix, root, key, reduce=True):
    # Limit extraction work on highly fragmented inputs.
    crossings = sum(np.count_nonzero(np.diff(mask, axis=i)) for i in range(3))
    check(0 < crossings <= 2_000_000, "No visible boundary or excessive surface complexity.")
    occupied = [
        np.flatnonzero(mask.any(axis=tuple(j for j in range(3) if j != i))) for i in range(3)
    ]
    first = np.array([a[0] for a in occupied])
    last = np.array([a[-1] for a in occupied])
    lo = np.maximum(0, first - 3)
    hi = np.minimum(mask.shape, last + 4)
    bounds = tuple(slice(a, b) for a, b in zip(lo, hi))
    field = mask[bounds].astype("float32")
    cut = bool(np.any(first == 0) or np.any(last == np.array(mask.shape) - 1))
    spacing = nib.affines.voxel_sizes(matrix)
    master = extract(field, lo, matrix)
    master.export(root / (key + ".ply"))
    raw, ref = measure(master)
    best = master
    method = "original"

    def accept(candidate, limit):
        if not len(candidate.faces):
            return False
        try:
            info, obj = measure(candidate)
        except ValueError:
            return False
        if (
            info["nonmanifold"]
            or info["crossing_faces"]
            or info["inverted_winding"]
            or info["components"] != raw["components"]
            or candidate.euler_number != master.euler_number
            or info["boundary_loops"] != raw["boundary_loops"]
            or bool(info["open_edges"]) != cut
        ):
            return False
        if mr.findMaxDistanceSq(ref, obj) > limit**2:
            return False
        # MeshLib's bidirectional estimate covers face interiors and may
        # underestimate the maximum by at most the specified tolerance.
        return np.sqrt(mr.findHausdorffDistance(ref, obj, 0.04).distSq) + 0.04 <= limit

    # Keep smoothing sub-voxel, in physical units. Never smooth across instances.
    level = 0.53 if reduce else 0.62
    # Keep the Gaussian under half a voxel even on the finer model grid.
    # Retry a gentler kernel before falling back to an unmodified master.
    for fraction in (0.43, 0.36, 0.25):
        sigma = min(0.43, fraction * spacing.min())
        soft = ndi.gaussian_filter(field, sigma / spacing, mode="nearest")
        if soft.max() <= level or soft.min() >= level:
            continue
        candidate = extract(soft, lo, matrix, level)
        if accept(candidate, 0.55):
            best = candidate
            method = "smoothed" if reduce else "smoothed+inset"
            break
    if reduce and len(best.faces) > 1000 and not cut:
        for fraction in [0.36, 0.65]:
            candidate = best.simplify_quadric_decimation(face_count=int(len(best.faces) * fraction))
            if accept(candidate, 0.60):
                best = candidate
                method += "+reduced"
                break
    stats, display = measure(best)
    best.export(root / (key + "-display.ply"))
    return best, dict(
        key=key,
        master=raw,
        display=stats,
        crop=cut,
        method=method,
        voxels=int(mask.sum()),
        surface_upper_mm=(
            float(np.sqrt(mr.findHausdorffDistance(ref, display, 0.04).distSq)) + 0.04
            if best is not master
            else 0.0
        ),
        max_vertex_to_surface_mm=float(np.sqrt(mr.findMaxDistanceSq(ref, display))),
    )


def combine(parts):
    vertices = []
    faces = []
    offset = 0
    for part in parts:
        vertices.append(part.vertices)
        faces.append(part.faces + offset)
        offset += len(part.vertices)
    return dict(
        verts=encode(np.vstack(vertices), "<f4") if parts else "",
        faces=encode(np.vstack(faces), "<u4") if parts else "",
        ends=np.cumsum([len(p.faces) * 3 for p in parts]).tolist(),
    )


def collisions(root, stats):
    result = []
    has_canal = any(part["key"] == "canal-01" for part in stats)
    for suffix in ["", "-display"]:
        shapes = []
        pairs = {}
        for info in stats:
            if has_canal and info["key"] == "cord-01":  # The canal envelope includes cord.
                continue
            mesh = tm.load_mesh(root / (info["key"] + suffix + ".ply"), process=False)
            _, obj = measure(mesh)
            for key, prior, bounds in shapes:
                if np.any(mesh.bounds[0] > bounds[1]) or np.any(mesh.bounds[1] < bounds[0]):
                    continue
                count = len(mr.findCollidingTriangles(obj, prior))
                if count:
                    pairs[key + "/" + info["key"]] = count
            shapes.append((info["key"], obj, mesh.bounds))
        result.append(pairs)
    (root / "contacts.json").write_text(
        json.dumps(dict(master=result[0], display=result[1]), indent=2)
    )
    return {key for pair in result[1] for key in pair.split("/")}


def build_parts(labels, groups, matrix, root):
    stats = []
    for name, codes in zip(NAMES, groups, strict=True):
        for index, code in enumerate(codes):
            key = f"{name}-{index + 1:02d}"
            mask = np.isin(labels, code)
            if not mask.any():
                continue
            _, info = part(mask, matrix, root, key)
            info["label"] = code
            stats.append(info)

    # Retry contacts without simplification and with a slightly inset isosurface.
    # An unaccepted retry must leave the previous display surface in place.
    for _ in range(len(stats) + 1):
        touching = collisions(root, stats)
        changed = False
        for i, info in enumerate(stats):
            if info["key"] in touching and not info.get("retried"):
                mask = np.isin(labels, info["label"])
                _, attempt = part(mask, matrix, root, info["key"], reduce=False)
                if "inset" in attempt["method"]:
                    stats[i] = attempt
                else:
                    _, stats[i] = part(mask, matrix, root, info["key"])
                stats[i]["label"] = info["label"]
                stats[i]["retried"] = True
                changed = True
        if not changed:
            break

    for p in stats:
        p["contact"] = p["key"] in touching
    (root / "checks.json").write_text(json.dumps(stats, indent=2, allow_nan=False))
    return [
        combine(
            [
                tm.load_mesh(root / (p["key"] + "-display.ply"), process=False)
                for p in stats
                if p["key"].startswith(group + "-")
            ]
        )
        for group in NAMES
    ]


def arrays(layer):
    vertices = np.frombuffer(b64decode(layer["verts"]), "<f4").reshape(-1, 3)
    faces = np.frombuffer(b64decode(layer["faces"]), "<u4").reshape(-1, 3)
    return vertices, faces


def review_bones(layer, review=None):
    """Only allow explicit, size-checked exclusions on this exact bone surface."""
    digest = hashlib.sha256(json.dumps(layer, sort_keys=True).encode()).hexdigest()
    vertices, faces = arrays(layer)
    edges = np.vstack((faces[:, :2], faces[:, 1:]))
    labels = tm.graph.connected_component_labels(edges, node_count=len(vertices))[faces[:, 0]]
    islands = {}
    start = 0
    for stop in layer["ends"]:
        end = stop // 3
        ids, seeds, counts = np.unique(labels[start:end], return_index=True, return_counts=True)
        for group, seed, count in zip(ids, seeds, counts, strict=True):
            # Ties for the largest connected component are also protected.
            if count < counts.max():
                islands[int(group)] = [int(start + seed), int(count)]
        start = end
    report = {"sha256": digest, "candidates": list(islands.values()), "islands": []}
    if review is None:
        return report
    check(
        isinstance(review, dict)
        and digest == review.get("sha256")
        and isinstance(review.get("islands"), list),
        "Review does not match the bone layer.",
    )
    keep = np.ones(len(faces), dtype=bool)
    for pair in review["islands"]:
        check(
            isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair),
            "Invalid island entry.",
        )
        seed, count = pair
        check(0 <= seed < len(faces) and keep[seed], "Invalid or duplicate fragment.")
        group = int(labels[seed])
        check(
            group in islands and islands[group][1] == count,
            "A selected component is protected or its size changed.",
        )
        keep[labels == group] = False
    if not keep.all():
        used, remapped = np.unique(faces[keep].ravel(), return_inverse=True)
        layer.update(
            verts=encode(vertices[used], "<f4"),
            faces=encode(remapped, "<u4"),
            ends=[int(keep[: stop // 3].sum()) * 3 for stop in layer["ends"]],
        )
    report["islands"] = review["islands"]
    return report


def viewer_export(layers):
    """Apply one center and scale across all four display layers."""
    meshes = [arrays(layer) for layer in layers]
    check(
        sum(len(v) for v, _ in meshes) <= codec.MAX_VERTICES
        and sum(len(f) for _, f in meshes) <= codec.MAX_TRIANGLES,
        "The surface exceeds viewer limits. Inspect the private PLY files.",
    )
    low = np.min([v.min(axis=0) for v, _ in meshes if len(v)], axis=0)
    high = np.max([v.max(axis=0) for v, _ in meshes if len(v)], axis=0)
    extent = (high - low).max()
    check(np.isfinite(extent) and extent > 0, "Invalid mesh extent.")
    center = (low + high) / 2
    display = []
    for vertices, faces in meshes:
        check(
            16 * (len(vertices) + len(faces)) <= codec.MAX_LAYER_BYTES,
            "A layer exceeds the viewer size limit.",
        )
        display.append(
            dict(
                verts=encode((vertices - center) * (240 / extent), "<f4"),
                faces=encode(faces, "<u4"),
            )
        )
    return {"format": "spine-model-v1", "layers": display}


def export(source, output, exclude=None):
    labels, linear = codec.read_volume(source)
    image = nib.load(source)
    check(image.header.get_xyzt_units()[0] == "mm", "NIfTI units must be millimetres.")
    basis = linear / np.linalg.norm(linear, axis=0)
    check(np.allclose(basis.T @ basis, np.eye(3), atol=2e-5), "Unsupported shear.")
    # Viewer axes are -R, S, A. Keep physical distances during all mesh checks.
    matrix = np.eye(4)
    matrix[:3, :3] = linear
    matrix[:3, 3] = -linear @ ((np.array(labels.shape) - 1) / 2)
    groups = codec.label_groups(labels, totalspineseg=True)
    review = None
    if exclude is not None:
        check(exclude.is_file() and exclude.stat().st_size <= 1024**2, "Invalid review file.")
        review = json.loads(exclude.read_text())
        check(isinstance(review, dict), "Invalid review file.")
    root = new_run(output)
    np.savetxt(root / "ras-from-mesh.txt", image.affine @ np.linalg.inv(matrix))
    layers = build_parts(labels, groups, matrix, root)
    report = review_bones(layers[0], review)
    (root / "bone-review.json").write_text(json.dumps(report, indent=2))
    result = viewer_export(layers)
    (root / "model.spine-model.json").write_text(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path, help="Two-stage integer label volume in mm")
    cli.add_argument("output", type=Path, help="New directory outside version control")
    cli.add_argument("--exclude", type=Path, help="Optional reviewed bone exclusions")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        export(args.source, args.output, args.exclude)
    except Rejected as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Mesh export failed. Check the labels, geometry, dependencies and output folder.")
    print(
        "Inspect checks.json and contacts.json before opening model.spine-model.json. Keep all files private."
    )
