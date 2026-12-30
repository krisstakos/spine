"""Make a private viewer mesh from one trusted integer NIfTI segmentation.

Default labels are background 0, bone 1, disc 2, canal 3 and cord 4.
Use --totalspineseg for two-stage TotalSpineSeg output. Requires nibabel,
numpy and scikit-image. Surfaces stay open at the acquisition boundaries.
"""

import base64
import json
import logging
import os
from pathlib import Path
import sys
import warnings

import nibabel as nib
import numpy as np
from skimage.measure import marching_cubes


REPO = Path(__file__).resolve().parents[1]
MAX_SIDE = 1024
MAX_VOXELS = 64 * 1024**2
MAX_INPUT_BYTES = 128 * 1024**2
MAX_VERTICES = 600_000
MAX_TRIANGLES = 1_000_000
MAX_LAYER_BYTES = 24 * 1024**2
USAGE = ("Usage: python tools/convert_labels.py [--totalspineseg] "
         "LABELS.nii.gz OUTPUT.spine-model.json")


class Rejected(Exception):
    """Only fixed messages may be shown to the operator."""


def require(condition, message):
    if not condition:
        raise Rejected(message)


def read_volume(path):
    require(path.is_file() and path.name.lower().endswith((".nii", ".nii.gz")),
            "Choose a single-file NIfTI volume (.nii or .nii.gz).")
    require(path.stat().st_size <= MAX_INPUT_BYTES, "Input exceeds 128 MiB.")
    image = nib.load(path)
    require(isinstance(image, (nib.Nifti1Image, nib.Nifti2Image))
            and len(image.shape) == 3 and all(2 <= n <= MAX_SIDE for n in image.shape),
            "Expected a 3D NIfTI image with dimensions from 2 to 1024.")
    data = image.dataobj
    require(data.dtype.kind in "iu" and data.slope == 1 and data.inter == 0,
            "Expected unscaled integer labels.")
    size = int(np.prod(image.shape))
    require(size <= MAX_VOXELS and size * data.dtype.itemsize <= MAX_INPUT_BYTES,
            "Decoded input exceeds 64 Mi voxels or 128 MiB.")

    # NIfTI maps voxel indices to RAS. Translation cancels on recentering.
    linear = image.affine[:3, :3]
    require(np.isfinite(image.affine).all() and np.linalg.matrix_rank(linear) == 3,
            "Invalid NIfTI affine.")
    transform = np.stack((-linear[0], linear[2], linear[1]))  # viewer: -R, S, A
    labels = np.asarray(data)
    require(labels.min() >= 0 and labels.max() <= 100, "Unknown label code.")
    return labels.astype(np.uint8, copy=False), transform


def label_groups(labels, totalspineseg):
    codes = set(np.unique(labels)) - {0}
    if totalspineseg:
        bones = codes.intersection(range(11, 51))
        discs = codes.intersection(range(63, 101))
        canal, cord = 2, 1
    else:
        bones, discs = codes & {1}, codes & {2}
        canal, cord = 3, 4
    require(codes <= bones | discs | {canal, cord}, "Unknown label code.")
    require(bones, "At least one bone label is required.")
    # Keep adjacent vertebrae distinct. The canal wraps the cord without a cavity.
    return ([(n,) for n in sorted(bones)], [(n,) for n in sorted(discs)],
            [(canal, cord)], [(cord,)])


def surface(mask, transform, remaining):
    if not mask.any():
        return None
    # Crop with one voxel of context where available. Never pad outside the scan.
    bounds = []
    for axis in range(3):
        occupied = np.flatnonzero(mask.any(axis=tuple(i for i in range(3) if i != axis)))
        bounds.append(slice(max(0, occupied[0]-1), occupied[-1]+2))
    crop = mask[tuple(bounds)]
    # Each crossing edge needs a vertex. Check before meshing noisy input.
    crossings = sum(np.count_nonzero(np.diff(crop, axis=i)) for i in range(3))
    require(crossings > 0, "A label fills the grid and has no visible boundary.")
    require(crossings <= remaining, "Mesh exceeds the vertex limit.")
    verts, faces, _, _ = marching_cubes(crop, level=0.5, gradient_direction="ascent")
    verts = (verts + [s.start for s in bounds]) @ transform.T
    if np.linalg.det(transform) < 0:
        faces = faces[:, ::-1]
    return verts, faces


def encode(array, dtype):
    return base64.b64encode(array.astype(dtype, copy=False).tobytes()).decode("ascii")


def convert(path, totalspineseg=False):
    labels, transform = read_volume(path)
    meshes = []
    low = np.full(3, np.inf)
    high = -low
    vertices = triangles = 0
    for group in label_groups(labels, totalspineseg):
        points, indices = [], []
        offset = 0
        for codes in group:
            mask = labels == codes[0]
            if len(codes) == 2:
                mask |= labels == codes[1]
            mesh = surface(mask, transform, MAX_VERTICES - vertices)
            if mesh is None:
                continue
            verts, faces = mesh
            vertices += len(verts)
            triangles += len(faces)
            require(vertices <= MAX_VERTICES and triangles <= MAX_TRIANGLES,
                    "Mesh exceeds 600000 vertices or 1000000 triangles.")
            low = np.minimum(low, verts.min(axis=0))
            high = np.maximum(high, verts.max(axis=0))
            points.append(verts)
            indices.append(faces + offset)
            offset += len(verts)
        meshes.append((np.vstack(points), np.vstack(indices)) if points else
                      (np.empty((0, 3)), np.empty((0, 3))))

    center = (low + high) / 2
    extent = (high - low).max()
    require(np.isfinite(extent) and extent > 0, "Invalid mesh extent.")
    layers = []
    for verts, faces in meshes:
        # Every XYZ or triangle triple occupies exactly 16 base64 characters.
        require(16 * (len(verts) + len(faces)) + len('{"verts":"","faces":""}') <= MAX_LAYER_BYTES,
                "An encoded layer exceeds 24 MiB.")
        layers.append(dict(verts=encode((verts - center) * (240 / extent), "<f4"),
                           faces=encode(faces, "<u4")))
    return {"format": "spine-model-v1", "layers": layers}


def save(source, output, totalspineseg):
    require(output.name.endswith(".spine-model.json"), "Use a .spine-model.json filename.")
    parent = output.parent.resolve(strict=True)
    require(not parent.is_relative_to(REPO) and not any(p.samefile(REPO) for p in
            (parent, *parent.parents)), "Choose a destination outside the viewer repository.")
    destination = parent / output.name
    require(not os.path.lexists(destination), "Destination already exists.")
    payload = convert(source, totalspineseg)
    fd = os.open(destination, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            json.dump(payload, stream, separators=(",", ":"), allow_nan=False)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def main(args):
    totalspineseg = "--totalspineseg" in args
    paths = [arg for arg in args if arg != "--totalspineseg"]
    if len(paths) != 2 or len(args) != 2 + int(totalspineseg) or any(
            str(arg).startswith("-") for arg in paths):
        print(USAGE, file=sys.stderr)
        return 2
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            save(Path(paths[0]), Path(paths[1]), totalspineseg)
    except Rejected as error:
        print(str(error), file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print("Conversion failed. Check file access and NIfTI data.", file=sys.stderr)
        return 1
    finally:
        logging.disable(previous)
    print("Saved locally. Keep this model private.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
