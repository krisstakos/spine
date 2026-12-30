"""Synthetic MR series only. No segmentation or machine learning packages required."""

import contextlib
import gzip
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import nibabel as nib
import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconstruction"))
import prepare as prep
import private_output


class PrepareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "private-source"
        self.folder.mkdir()
        self.output = self.root / "private-target.nii.gz"
        self.study, self.series, self.frame = (generate_uid() for _ in range(3))

    def slice(self, name, index, **overrides):
        path = self.folder / name
        meta = FileMetaDataset()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian
        meta.MediaStorageSOPClassUID = MRImageStorage
        ds = FileDataset(path, {}, file_meta=meta, preamble=bytes(128))
        ds.SOPClassUID = MRImageStorage
        ds.SOPInstanceUID = generate_uid()
        ds.StudyInstanceUID = self.study
        ds.SeriesInstanceUID = self.series
        ds.FrameOfReferenceUID = self.frame
        ds.PatientID = "private-id"
        ds.PatientName = "Private^Example"
        ds.SeriesDescription = "private-description"
        ds.Modality = "MR"
        ds.Rows, ds.Columns = 3, 5
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.PixelRepresentation = 0
        ds.BitsStored = ds.BitsAllocated = 16
        ds.HighBit = 15
        ds.ImageOrientationPatient = [0.6, 0.8, 0, 0, 0, 1]
        ds.ImagePositionPatient = [31 + 2 * index, -4 - 1.5 * index, 9]
        ds.PixelSpacing = [1.5, 0.25]
        ds.SliceThickness = 2
        ds.SpacingBetweenSlices = 2.5
        ds.InstanceNumber = 20 - index
        ds.WindowWidth, ds.WindowCenter = 8, 4
        ds.PixelData = (np.arange(15, dtype="<u2") + 56000 + 100 * index).tobytes()
        for key, value in overrides.items():
            setattr(ds, key, value)
        meta.MediaStorageSOPInstanceUID = ds.SOPInstanceUID
        ds.save_as(path, enforce_file_format=True)
        return ds.SOPInstanceUID

    def reject(self, output=None):
        log = io.StringIO()
        with contextlib.redirect_stderr(log), contextlib.redirect_stdout(log):
            status = prep.main([str(self.folder), str(output or self.output)])
        self.assertEqual(status, 1, log.getvalue())
        for secret in (
            "private-",
            "Private^",
            self.study,
            self.series,
            self.frame,
            str(self.root),
            "Traceback",
        ):
            self.assertNotIn(secret, log.getvalue())
        return log.getvalue()

    def test_scanner_coordinates_physical_order_and_pixels(self):
        self.slice("a", 2)
        self.slice("b", 0)
        uid = self.slice("c", 1)
        cmd = [sys.executable, "-B", prep.__file__, self.folder, self.output]
        result = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("private-", result.stdout + result.stderr)
        volume = nib.load(self.output)
        self.assertEqual(volume.shape, (5, 3, 3))
        self.assertEqual(volume.get_data_dtype(), np.float32)
        self.assertEqual(volume.header.get_xyzt_units()[0], "mm")
        self.assertEqual(volume.get_sform(coded=True)[1], 1)
        np.testing.assert_allclose(
            volume.affine,
            [
                [-0.15, 0, -2, -31],
                [-0.2, 0, 1.5, 4],
                [0, 1.5, 0, 9],
                [0, 0, 0, 1],
            ],
            atol=1e-6,
        )
        for k in range(3):
            values = np.arange(15).reshape(3, 5).T + 56000 + 100 * k
            np.testing.assert_array_equal(volume.dataobj[:, :, k], values)
        self.assertEqual(self.output.stat().st_mode & 0o077, 0)
        compressed = self.output.read_bytes()
        self.assertFalse(compressed[3] & 8)  # No gzip filename.
        raw = gzip.decompress(compressed)
        for secret in ("private-", "Private^", self.study, self.series, self.frame, uid):
            self.assertNotIn(secret.encode(), raw)

    def test_unsigned_12_bit_pixels(self):
        for i in range(2):
            self.slice(str(i), i, BitsStored=12, HighBit=11)
        prep.prepare(self.folder, self.output)
        expected = (np.arange(15).reshape(3, 5).T + 56000) & 4095
        np.testing.assert_array_equal(nib.load(self.output).dataobj[:, :, 0], expected)

    def test_mixed_and_ambiguous_series(self):
        uid = self.slice("a", 0)
        self.reject()
        for changes in (
            dict(StudyInstanceUID=generate_uid()),
            dict(SeriesInstanceUID=generate_uid()),
            dict(FrameOfReferenceUID=generate_uid()),
            dict(PatientID="other"),
            dict(SOPInstanceUID=uid),
            dict(AcquisitionNumber=2),
            dict(EchoNumbers=3),
            dict(TemporalPositionIdentifier=3),
            dict(RescaleSlope=2),
            dict(PixelRepresentation=1),
            dict(ImagePositionPatient=[31, -4, 9]),
            dict(ImageOrientationPatient=[0, 1, 0, 0, 0, 1]),
            dict(PixelSpacing=[1, 1]),
        ):
            with self.subTest(field=next(iter(changes))):
                self.slice("b", 1, **changes)
                self.reject()
                self.assertFalse(self.output.exists())

    def test_missing_and_irregular_slices(self):
        self.slice("a", 0)
        self.slice("b", 2)
        self.assertIn("spacing", self.reject())
        self.slice("c", 3)
        self.reject()
        self.assertFalse(self.output.exists())

    def test_missing_patient_identity(self):
        for i in range(2):
            self.slice(str(i), i, PatientID="")
        self.assertIn("patient ID", self.reject())
        self.assertFalse(self.output.exists())

    def test_changed_folder_and_unrelated_files(self):
        self.slice("a", 0)
        self.slice("b", 1)
        stack = prep.stack

        def changed(files):
            result = stack(files)
            (self.folder / "private-extra").write_bytes(b"private-data")
            return result

        with patch.object(prep, "stack", changed):
            self.assertIn("changed", self.reject())
        self.reject()
        self.assertFalse(self.output.exists())

    def test_desktop_metadata(self):
        self.slice("a", 0)
        self.slice("b", 1)
        (self.folder / ".DS_Store").touch()
        (self.folder / "Thumbs.db").touch()
        prep.prepare(self.folder, self.output)
        self.assertEqual(nib.load(self.output).shape, (5, 3, 2))

    def test_private_destinations_and_no_clobber(self):
        self.slice("a", 0)
        self.slice("b", 1)
        self.reject(self.root / "invalid.nii")
        self.reject(self.folder / self.output.name)
        self.output.write_bytes(b"keep")
        self.reject()
        self.assertEqual(self.output.read_bytes(), b"keep")
        repo = self.root / "checkout"
        (repo / "sub").mkdir(parents=True)
        alias = self.root / "alias"
        alias.symlink_to(repo, target_is_directory=True)
        with patch.object(private_output, "REPO", repo):
            self.assertIn("Git", self.reject(alias / "sub" / self.output.name))
        (repo / ".git").touch()
        self.assertIn("Git", self.reject(repo / "sub" / self.output.name))
        self.assertFalse((repo / "sub" / self.output.name).exists())

    def test_failed_write_cleanup(self):
        self.slice("a", 0)
        self.slice("b", 1)
        with patch.object(nib.Nifti1Image, "to_file_map", side_effect=OSError("private-error")):
            self.reject()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
