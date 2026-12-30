"""Convert one trusted local MR study. The resulting images are still private.

Usage: python tools/convert_dicom.py INPUT_DIR OUTPUT.spine-study.json
Requires pydicom 3.0.2. No network access or external decoder is needed.
"""

import base64
import json
import logging
import math
import os
from pathlib import Path
import struct
import sys
import warnings

from pydicom import dcmread
from pydicom.filereader import read_file_meta_info
from pydicom.multival import MultiValue
from pydicom.uid import ExplicitVRLittleEndian, ImplicitVRLittleEndian, MRImageStorage


REPO = Path(__file__).resolve().parents[1]
MAX_FILES = 512
MAX_SERIES = 32
MAX_SIDE = 2048
MAX_FILE_BYTES = 16 * 1024**2
MAX_TOTAL_BYTES = 128 * 1024**2
SYNTAXES = (ExplicitVRLittleEndian, ImplicitVRLittleEndian)
LUTS = ("ModalityLUTSequence", "PresentationLUTSequence", "VOILUTSequence",
        "RealWorldValueMappingSequence")
TAGS = """
SOPInstanceUID SOPClassUID Modality PatientID IssuerOfPatientID PatientName
PatientBirthDate StudyInstanceUID SeriesInstanceUID FrameOfReferenceUID
Rows Columns PixelSpacing SliceThickness ImageOrientationPatient ImagePositionPatient
BitsAllocated BitsStored HighBit PixelRepresentation NumberOfFrames SamplesPerPixel
PhotometricInterpretation PixelData RescaleIntercept RescaleSlope PresentationLUTShape
VOILUTFunction WindowWidth WindowCenter
""".split() + list(LUTS)
USAGE = "Usage: python tools/convert_dicom.py INPUT_DIR OUTPUT.spine-study.json"


class Rejected(Exception):
    """Only fixed messages, never DICOM fields, paths, or parser errors."""


def require(condition, message):
    if not condition:
        raise Rejected(message)


def study_files(folder):
    require(folder.is_dir() and not folder.is_symlink(), "Choose a local directory.")
    pending = [folder]
    files = []
    total = 0
    while pending:
        for path in pending.pop().iterdir():
            require(not path.is_symlink(), "Symbolic links are unsupported.")
            if path.is_dir():
                pending.append(path)
                continue
            require(path.is_file(), "Only regular files are supported.")
            size = path.stat().st_size
            total += size
            require(size <= MAX_FILE_BYTES and total <= MAX_TOTAL_BYTES,
                    "Limit exceeded (16 MiB per file, 128 MiB total).")
            files.append(path)
            require(len(files) <= MAX_FILES, "Limit exceeded (512 files).")
    require(files, "No input files found.")
    return sorted(files)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def normal(orientation):
    x, y, z, a, b, c = orientation
    return (y*c - z*b, z*a - x*c, x*b - y*a)


def plane(axis):
    axes = list(map(abs, axis))
    if max(axes) < math.cos(math.radians(15)):
        return "Oblique"
    return ("Sagittal", "Coronal", "Axial")[axes.index(max(axes))]


def numbers(values, count):
    result = list(map(float, values))
    require(len(result) == count and all(map(math.isfinite, result)),
            "Invalid geometry or window values.")
    return result


def window(ds, raw):
    def first(value):
        return float(value[0] if isinstance(value, MultiValue) else value)

    try:
        width, center = first(ds.WindowWidth), first(ds.WindowCenter)
        if width >= 1 and math.isfinite(width) and math.isfinite(center):
            return width, center
    except (AttributeError, TypeError, IndexError, ValueError):
        pass
    low, high = 65535, 0
    for (sample,) in struct.iter_unpack("<H", raw):
        if sample < low:
            low = sample
        if sample > high:
            high = sample
    return high - low + 1, (high + low + 1) / 2


def decode(ds):
    meta = ds.file_meta
    require(meta.TransferSyntaxUID in SYNTAXES
            and ds.SOPClassUID == meta.MediaStorageSOPClassUID == MRImageStorage
            and ds.Modality == "MR" and int(ds.get("NumberOfFrames", 1)) == 1,
            "Expected classic uncompressed single-frame little-endian MR images.")
    require(ds.SamplesPerPixel == 1 and ds.PhotometricInterpretation == "MONOCHROME2"
            and ds.PixelRepresentation == 0 and ds.BitsAllocated == 16
            and ds.BitsStored in (12, 16) and ds.HighBit == ds.BitsStored - 1,
            "Expected unsigned MONOCHROME2 with 12 or 16 bits in 16-bit words.")
    require(float(ds.get("RescaleSlope", 1)) == 1
            and float(ds.get("RescaleIntercept", 0)) == 0
            and ds.get("PresentationLUTShape", "IDENTITY") == "IDENTITY"
            and ds.get("VOILUTFunction", "LINEAR") == "LINEAR"
            and not any(tag in ds for tag in LUTS),
            "Only identity rescaling and linear windowing are supported.")

    rows, cols = ds.Rows, ds.Columns
    raw = ds.PixelData
    require(0 < rows <= MAX_SIDE and 0 < cols <= MAX_SIDE and len(raw) == 2*rows*cols,
            "Invalid pixel data or dimensions over 2048.")
    if ds.BitsStored == 12:
        # Never pass along unused bits, which may contain embedded overlays.
        raw = bytearray(raw)
        raw[1::2] = raw[1::2].translate(bytes(i & 15 for i in range(256)))

    spacing = numbers(ds.PixelSpacing, 2)
    thickness = numbers([ds.SliceThickness], 1)[0]
    orientation = numbers(ds.ImageOrientationPatient, 6)
    position = numbers(ds.ImagePositionPatient, 3)
    u, v = orientation[:3], orientation[3:]
    require(min(spacing) > 0 and thickness > 0 and abs(dot(u, v)) < 1e-4
            and abs(dot(u, u) - 1) < 1e-4 and abs(dot(v, v) - 1) < 1e-4,
            "Invalid pixel spacing, slice thickness or orientation.")
    width, center = window(ds, raw)
    # Construct every field explicitly. Position is used only for ordering.
    return position, dict(rows=rows, cols=cols, spacing=spacing, thickness=thickness,
                          orientation=orientation, width=width, center=center,
                          pixels=base64.b64encode(raw).decode("ascii"))


def assemble(number, slices):
    reference = slices[0][1]
    axis = normal(reference["orientation"])
    axis = tuple(v / math.hypot(*axis) for v in axis)
    slices.sort(key=lambda item: dot(axis, item[0]))
    origin = slices[0][0]
    if len(slices) > 1:
        step = (dot(axis, slices[-1][0]) - dot(axis, origin)) / (len(slices) - 1)
        require(step > 0.001, "Duplicate slice positions.")
    for index, (pos, image) in enumerate(slices):
        require(all(image[k] == reference[k] for k in ("rows", "cols", "spacing", "thickness"))
                and math.dist(image["orientation"], reference["orientation"]) <= 1e-4,
                "Inconsistent geometry within a series.")
        if index:
            expected = [p + index * step * a for p, a in zip(origin, axis)]
            require(math.dist(pos, expected) <= min(0.05, step * 0.05),
                    "Slices must be aligned and regularly spaced.")
    return dict(number=number, title=plane(axis), images=[image for _, image in slices])


def convert(folder):
    identity = None
    instances = set()
    groups = {}
    for path in study_files(folder):
        # Reject deflated datasets before dcmread can decompress any data.
        require(read_file_meta_info(path).get("TransferSyntaxUID") in SYNTAXES,
                "Only uncompressed little-endian DICOM files are supported.")
        ds = dcmread(path, specific_tags=TAGS)
        require(all(uid.is_valid for uid in (ds.StudyInstanceUID, ds.SeriesInstanceUID,
                                             ds.SOPInstanceUID))
                and ds.file_meta.MediaStorageSOPInstanceUID == ds.SOPInstanceUID,
                "Missing or inconsistent DICOM identifiers.")
        patient = tuple(str(ds.get(tag, "")) for tag in
                        ("PatientID", "IssuerOfPatientID", "PatientName", "PatientBirthDate"))
        require(patient[0].strip(), "A patient ID is required to check for mixed inputs.")
        current = (patient, ds.StudyInstanceUID)
        require(identity is None or identity == current, "Mixed patients or studies.")
        identity = current
        require(ds.SOPInstanceUID not in instances, "Duplicate image.")
        instances.add(ds.SOPInstanceUID)
        frame = ds.get("FrameOfReferenceUID")
        expected, slices = groups.setdefault(ds.SeriesInstanceUID, (frame, []))
        require(frame == expected, "Mixed frames of reference within a series.")
        require(len(groups) <= MAX_SERIES, "Limit exceeded (32 series).")
        slices.append(decode(ds))
    series = [assemble(i, items) for i, (_, items) in enumerate(groups.values(), 1)]
    return {"format": "spine-local-v1", "series": series}


def save(folder, output):
    require(output.name.endswith(".spine-study.json"), "Use a .spine-study.json filename.")
    parent = output.parent.resolve(strict=True)
    require(not parent.is_relative_to(REPO) and not any(p.samefile(REPO) for p in
            (parent, *parent.parents)), "Choose a destination outside the viewer repository.")
    destination = parent / output.name
    require(not os.path.lexists(destination), "Destination already exists.")
    payload = convert(folder)
    fd = os.open(destination, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            json.dump(payload, stream, separators=(",", ":"), allow_nan=False)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def main(args):
    if len(args) != 2:
        print(USAGE, file=sys.stderr)
        return 2
    # Parser diagnostics can quote the original record or path.
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            save(Path(args[0]), Path(args[1]))
    except Rejected as error:
        print(str(error), file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print("Conversion failed. Check file access and required MR DICOM fields.", file=sys.stderr)
        return 1
    finally:
        logging.disable(previous)
    print("Saved locally. Images may identify a person. Keep this file private.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
