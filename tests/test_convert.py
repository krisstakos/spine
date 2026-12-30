"""Synthetic-only tests. Run python -m unittest discover -s tests -p test_convert.py."""

import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import (
    DeflatedExplicitVRLittleEndian, ExplicitVRLittleEndian,
    ImplicitVRLittleEndian, MRImageStorage, generate_uid,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import convert_dicom as converter
import private_output


class ConvertTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "private-directory"
        self.folder.mkdir()
        self.out = self.root / "test.spine-study.json"
        self.study, self.series = generate_uid(), generate_uid()

    def write(self, name, z=0, value=1, syntax=ExplicitVRLittleEndian, **kwargs):
        path = self.folder / name
        path.parent.mkdir(exist_ok=True, parents=True)
        meta = FileMetaDataset()
        meta.TransferSyntaxUID = syntax
        meta.MediaStorageSOPClassUID = MRImageStorage
        meta.MediaStorageSOPInstanceUID = generate_uid()
        ds = FileDataset(path, {}, file_meta=meta, preamble=bytes(128))
        ds.SOPClassUID = MRImageStorage
        ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
        ds.StudyInstanceUID = self.study
        ds.SeriesInstanceUID = self.series
        ds.PatientID = "private-id"
        ds.PatientName = "Secret^Name"
        ds.PatientBirthDate = "19700101"
        ds.SeriesNumber = 91
        ds.SeriesDescription = "private-text"
        ds.Modality = "MR"
        ds.Rows, ds.Columns = 2, 3
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.PixelRepresentation = 0
        ds.BitsStored = ds.BitsAllocated = 16
        ds.HighBit = 15
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [0, 0, z]
        ds.PixelSpacing = [0.6, 0.7]
        ds.SliceThickness = 2.5
        ds.PixelData = struct.pack("<6H", *range(value, value + 6))
        for key, item in kwargs.items():
            setattr(ds, key, item)
        ds.save_as(path, enforce_file_format=True)
        return ds.SOPInstanceUID

    def run_cli(self, ok=False, output=None):
        log = io.StringIO()
        with contextlib.redirect_stderr(log), contextlib.redirect_stdout(log):
            status = converter.main([str(self.folder), str(output or self.out)])
        self.assertEqual(status, 0 if ok else 1, log.getvalue())
        for excluded in ("private-", "Secret", "19700101", self.study, self.series,
                         str(self.root), "Traceback"):
            self.assertNotIn(excluded, log.getvalue())
        return log.getvalue()

    def test_schema_physical_order_window_and_privacy(self):
        uid = self.write("a", z=5, value=50, WindowWidth=[200, 400], WindowCenter=[90, 180])
        self.write("b", z=0, value=10, syntax=ImplicitVRLittleEndian)
        self.write("nested/c", z=2.5, value=20)
        self.write("other", SeriesInstanceUID=generate_uid(),
                   ImageOrientationPatient=[0, 1, 0, 0, 0, 1])
        self.run_cli(ok=True)
        text = self.out.read_text()
        self.assertEqual(self.out.stat().st_mode & 0o077, 0)
        for private in [uid, self.study, self.series, "private-", "Secret", "19700101"]:
            self.assertNotIn(private, text)
        result = json.loads(text)
        self.assertEqual(set(result), {"format", "series"})
        self.assertEqual(result["format"], "spine-local-v1")
        axial, sagittal = result["series"]
        self.assertEqual(set(axial), {"number", "title", "images"})
        self.assertEqual([(s["number"], s["title"]) for s in result["series"]],
                         [(1, "Axial"), (2, "Sagittal")])
        self.assertEqual(len(sagittal["images"]), 1)
        self.assertEqual(len(axial["images"]), 3)
        for image, value in zip(axial["images"], (10, 20, 50)):
            self.assertEqual(image, dict(rows=2, cols=3, spacing=[.6, .7], thickness=2.5,
                orientation=[1, 0, 0, 0, 1, 0], width=200 if value == 50 else 6,
                center=90 if value == 50 else value + 3,
                pixels=base64.b64encode(struct.pack("<6H", *range(value, value+6))).decode()))

    def test_12_bit_unused_bits_removed(self):
        self.write("a", value=0xE001, BitsStored=12, HighBit=11)
        self.run_cli(ok=True)
        img = json.loads(self.out.read_text())["series"][0]["images"][0]
        self.assertEqual(base64.b64decode(img["pixels"]), struct.pack("<6H", *range(1, 7)))
        self.assertEqual(img["width"], 6)

    def test_incompatible_images_and_mixed_records(self):
        self.write("a")
        for overrides in [dict(StudyInstanceUID=generate_uid()), dict(PatientID="other"),
                          dict(PatientName="Other"), dict(PatientID=""),
                          dict(PhotometricInterpretation="MONOCHROME1"), dict(NumberOfFrames=2),
                          dict(Modality="CT"), dict(PixelRepresentation=1), dict(BitsStored=8),
                          dict(PixelData=bytes(2)), dict(RescaleSlope=2), dict(RescaleIntercept=-1),
                          dict(PixelSpacing=[1, 1]), dict(SliceThickness=0),
                          dict(ImageOrientationPatient=[1, 0, 0, 1, 0, 0]),
                          dict(ImagePositionPatient=[1, 1, 2]), dict(ImagePositionPatient=[0, 0, 0])]:
            with self.subTest(overrides=overrides):
                self.write("b", z=2, **overrides)
                self.run_cli()
                self.assertFalse(self.out.exists())

    def test_irregular_gaps(self):
        for z in [0, 2, 7]:
            self.write(str(z), z=z)
        self.assertIn("regularly spaced", self.run_cli())

    def test_deflated_dataset_rejected_before_decode(self):
        self.write("a", syntax=DeflatedExplicitVRLittleEndian)
        with patch.object(converter, "dcmread") as read:
            self.assertIn("uncompressed", self.run_cli())
            read.assert_not_called()

    def test_cli_and_negative_axis(self):
        for y in (0, 3, 6):
            self.write(str(y), ImageOrientationPatient=[1, 0, 0, 0, 0, 1],
                       ImagePositionPatient=[0, y, 0], value=y)
        command = [sys.executable, "-B", converter.__file__, self.folder, self.out]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("private", result.stdout)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        group = json.loads(self.out.read_text())["series"][0]
        self.assertEqual(group["title"], "Coronal")
        self.assertEqual([image["center"] for image in group["images"]], [9, 6, 3])

    def test_malformed_input_and_limits(self):
        (self.folder / "private-file").write_bytes(b"private-secret")
        self.run_cli()
        self.write("private-file")
        for limit in ("MAX_TOTAL_BYTES", "MAX_FILE_BYTES", "MAX_FILES", "MAX_SERIES", "MAX_SIDE"):
            with self.subTest(limit=limit), patch.object(converter, limit, 0):
                self.run_cli()
                self.assertFalse(self.out.exists())

    def test_only_known_desktop_metadata_is_ignored(self):
        self.write("nested/image")
        (self.folder / ".DS_Store").touch()
        (self.folder / "nested/Thumbs.db").touch()
        self.run_cli(ok=True)
        (self.folder / ".unrelated").touch()
        self.run_cli(output=self.root / "other.spine-study.json")

    def test_refuse_other_checkouts_and_input_folder(self):
        self.write("a")
        self.assertIn("input folder", self.run_cli(output=self.folder / self.out.name))
        repo = self.root / "another"
        (repo / ".git").mkdir(parents=True)
        (repo / "sub").mkdir()
        target = repo / "sub" / self.out.name
        self.assertIn("Git", self.run_cli(output=target))
        self.assertFalse(target.exists())

    def test_exclusive_write_and_cleanup_after_failed_export(self):
        with self.assertRaises(ValueError):
            private_output.write_json(self.out, {"invalid": float("nan")})
        self.assertFalse(self.out.exists())
        self.out.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            private_output.write_json(self.out, {})
        self.assertEqual(self.out.read_bytes(), b"keep")

    def test_destinations_and_existing_data(self):
        self.write("a")
        self.out.write_bytes(b"unchanged")
        self.run_cli()
        self.assertEqual(self.out.read_bytes(), b"unchanged")
        self.run_cli(output=self.root / "invalid.json")
        # A temporary mock repository keeps even a failed test away from the real one.
        repo = self.root / "repo"
        (repo / "sub").mkdir(parents=True)
        (self.root / "alias").symlink_to(repo, target_is_directory=True)
        with patch.object(private_output, "REPO", repo):
            for dest in [repo, repo / "sub", self.root / "alias"]:
                self.assertIn("outside", self.run_cli(output=dest / self.out.name))
                self.assertFalse((dest / self.out.name).exists())


if __name__ == "__main__":
    unittest.main()
