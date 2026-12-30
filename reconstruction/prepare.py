"""Stack one trusted folder of classic MR slices into a private NIfTI volume."""

import base64
import gzip
import logging
import os
import sys
import warnings
from pathlib import Path

import nibabel as nib
import numpy as np
from pydicom import dcmread
from pydicom.filereader import read_file_meta_info

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import convert_dicom as dicom  # noqa: E402
from convert_dicom import Rejected, require  # noqa: E402

SERIES_FIELDS = (
    "PatientID",
    "IssuerOfPatientID",
    "PatientName",
    "PatientBirthDate",
    "StudyInstanceUID",
    "SeriesInstanceUID",
    "FrameOfReferenceUID",
    "BitsStored",
    "SeriesNumber",
    "AcquisitionNumber",
    "EchoNumbers",
    "TemporalPositionIdentifier",
    "SpacingBetweenSlices",
)
TAGS = sorted(set(dicom.TAGS).union(SERIES_FIELDS))


def snapshot(folder):
    """Catch files added, removed or replaced while the volume is being built."""
    files = {}
    for path in dicom.study_files(folder):
        stat = path.stat()
        files[path] = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return files


def stack(files):
    require(len(files) >= 2, "At least two slices are required.")
    slices = []
    instances = set()
    series = None
    for path in files:
        require(
            read_file_meta_info(path).get("TransferSyntaxUID") in dicom.SYNTAXES,
            "Only uncompressed little-endian DICOM files are supported.",
        )
        ds = dcmread(path, specific_tags=TAGS)
        require(
            all(
                uid.is_valid
                for uid in (ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.SOPInstanceUID)
            )
            and ds.file_meta.MediaStorageSOPInstanceUID == ds.SOPInstanceUID,
            "Missing or inconsistent DICOM identifiers.",
        )
        require(ds.SOPInstanceUID not in instances, "Duplicate DICOM image.")
        instances.add(ds.SOPInstanceUID)
        require(str(ds.get("PatientID") or "").strip(), "A patient ID is required.")
        if "FrameOfReferenceUID" in ds:
            require(ds.FrameOfReferenceUID.is_valid, "Invalid frame of reference.")
        identity = tuple(ds.get(field) for field in SERIES_FIELDS)
        require(series is None or series == identity, "Expected a single consistent MR series.")
        series = identity
        slices.append(dicom.decode(ds))

    # The viewer validator sorts by position along the slice normal and checks
    # orientation, spacing, dimensions and alignment. Keep the sorted origins.
    dicom.assemble(1, slices)
    positions = np.array([position for position, _ in slices])
    step = (positions[-1] - positions[0]) / (len(slices) - 1)
    require(
        np.allclose(np.diff(positions, axis=0), step, rtol=0, atol=0.005),
        "Irregular slice spacing.",
    )
    if "SpacingBetweenSlices" in ds:
        require(
            np.isclose(float(ds.SpacingBetweenSlices), np.linalg.norm(step), rtol=0, atol=0.005),
            "Slice spacing disagrees with positions.",
        )

    first = slices[0][1]
    row_spacing, column_spacing = first["spacing"]
    column_axis, row_axis = np.reshape(first["orientation"], (2, 3))
    affine = np.eye(4)
    affine[:3, :3] = np.column_stack((column_axis * column_spacing, row_axis * row_spacing, step))
    affine[:3, 3] = positions[0]
    affine[:2] *= -1  # Patient LPS to scanner RAS.
    require(np.isfinite(affine.astype(np.float32)).all(), "Invalid scanner geometry.")

    # NIfTI indices are (column, row, slice). Use the validated pixel words
    # without windowing. Every unsigned 16-bit value is exact in float32.
    shape = first["rows"], first["cols"]
    voxels = np.empty((shape[1], shape[0], len(slices)), dtype=np.float32, order="F")
    for index, (_, image) in enumerate(slices):
        words = np.frombuffer(base64.b64decode(image["pixels"]), dtype="<u2")
        voxels[:, :, index] = words.reshape(shape).T
    volume = nib.Nifti1Image(voxels, affine)
    volume.header.set_xyzt_units("mm")
    volume.set_sform(affine, code="scanner")
    return volume


def destination_for(folder, output):
    require(output.name.endswith(".nii.gz"), "Choose a .nii.gz output file.")
    parent = output.parent.resolve(strict=True)
    for ancestor in (parent, *parent.parents):
        require(
            not ancestor.samefile(REPO) and not os.path.lexists(ancestor / ".git"),
            "Choose a destination outside all Git checkouts.",
        )
        require(not ancestor.samefile(folder), "Choose a destination outside the input folder.")
    destination = parent / output.name
    require(not os.path.lexists(destination), "Destination already exists.")
    return destination


def prepare(folder: Path, output: Path) -> None:
    """Write a new private .nii.gz file. Failures never include source identifiers."""
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            destination = destination_for(folder, output)
            files = snapshot(folder)
            volume = stack(files)
            require(files == snapshot(folder), "The source folder changed during conversion.")
            fd = os.open(destination, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
            try:
                # The default gzip header can contain a filename. Explicitly omit it.
                with os.fdopen(fd, "wb") as stream:
                    with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as data:
                        volume.to_file_map({"image": nib.FileHolder(fileobj=data)})
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
    except Rejected:
        raise
    except Exception:
        raise Rejected("Cannot prepare volume. Check MR DICOM files and file access.") from None
    finally:
        logging.disable(previous)


def main(args):
    if len(args) != 2:
        print("Usage: python reconstruction/prepare.py INPUT_DIR OUTPUT.nii.gz", file=sys.stderr)
        return 2
    try:
        prepare(Path(args[0]), Path(args[1]))
    except Rejected as error:
        print(str(error), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Conversion interrupted.", file=sys.stderr)
        return 1
    print("Saved locally. The volume and its scanner coordinates are private.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
