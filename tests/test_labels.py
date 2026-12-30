"""Synthetic NIfTI tests. Run python -m unittest discover -s tests -p test_labels.py."""

import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import nibabel as nib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import convert_labels as converter
import private_output


def decode(layer):
    def unpack(key, dtype):
        raw = base64.b64decode(layer[key], validate=True)
        return np.frombuffer(raw, dtype).reshape(-1, 3)

    return unpack("verts", "<f4"), unpack("faces", "<u4")


class LabelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "private-source.nii.gz"
        self.output = self.root / "private-target.spine-model.json"
        self.labels = np.zeros((12, 12, 12), dtype=np.uint8)
        self.labels[2:6, 2:5, 2:4] = 1

    def write(self, affine=None, scale=None):
        image = nib.Nifti1Image(self.labels, np.eye(4) if affine is None else affine)
        image.header["descrip"] = b"private-description"
        if scale:
            image.header.set_slope_inter(scale, 0)
        nib.save(image, self.source)

    def rejected(self, *args, output=None):
        log = io.StringIO()
        with contextlib.redirect_stderr(log), contextlib.redirect_stdout(log):
            status = converter.main([str(self.source), str(output or self.output), *args])
        self.assertNotEqual(status, 0)
        self.assertNotIn("private-", log.getvalue())
        self.assertNotIn(str(self.root), log.getvalue())
        self.assertNotIn("Traceback", log.getvalue())
        return log.getvalue()

    def test_outward_winding_and_normalization(self):
        for x in (2, -2):
            affine = np.diag([x, 3, 5, 1])
            affine[:3, 3] = [125, -962, 412]
            self.write(affine)
            layers = converter.convert(self.source)["layers"]
            v, f = decode(layers[0])
            np.testing.assert_allclose(v.min(axis=0), [-96, -120, -108])
            np.testing.assert_allclose(v.max(axis=0), [96, 120, 108])
            a, b, c = v[f].transpose(1, 0, 2)
            self.assertTrue(((np.cross(b-a, c-a) * a).sum(axis=1) > 0).all())
            self.assertEqual(layers[1:], [{"verts": "", "faces": ""}] * 3)

    def test_viewer_axes_and_no_affine_translation_in_output(self):
        self.labels[:] = 0
        self.labels[2, 2, 2] = 1
        self.labels[4, 5, 6] = 2
        self.write()
        first = converter.convert(self.source)
        bone, disc = [decode(layer)[0] for layer in first["layers"][:2]]
        np.testing.assert_allclose(disc.mean(axis=0)-bone.mean(axis=0), [-96, 192, 144])
        affine = np.eye(4)
        affine[:3, 3] = [125, -962, 412]
        self.write(affine)
        self.assertEqual(first, converter.convert(self.source))

    def test_open_edges(self):
        self.labels[:] = 0
        self.labels[0:4, 1:7, 1:4] = 1
        self.write()
        verts, _ = decode(converter.convert(self.source)["layers"][0])
        # First boundary at voxel 0, last at 3.5, with a scale of 240/6.
        np.testing.assert_allclose(np.ptp(verts, axis=0), [140, 120, 240])

    def test_canal_encloses_cord(self):
        self.labels[6:11, 6:11, 6:11] = 3
        self.write()
        before = converter.convert(self.source)["layers"]
        self.labels[8, 8, 8] = 4
        self.write()
        after = converter.convert(self.source)["layers"]
        self.assertEqual(before[2], after[2])
        self.assertTrue(after[3]["verts"])

    def test_cord_does_not_create_a_missing_canal(self):
        for two_stage, bone, cord in [(False, 1, 4), (True, 11, 1)]:
            with self.subTest(two_stage=two_stage):
                self.labels.fill(0)
                self.labels[2:6, 2:5, 2:4] = bone
                self.labels[8, 8, 8] = cord
                self.write()
                layers = converter.convert(self.source, two_stage)["layers"]
                self.assertEqual(layers[2], {"verts": "", "faces": ""})
                self.assertTrue(layers[3]["faces"])

    def test_cli_and_separate_vertebrae(self):
        self.labels[:] = 0
        self.labels[2, 2, 2] = 11
        self.labels[3, 2, 2] = 50
        self.labels[5, 5, 5] = 63
        self.labels[6, 5, 5] = 100
        self.labels[8, 8, 8] = 1
        self.labels[8, 9, 8] = 2
        self.write()
        self.rejected()
        command = [sys.executable, "-B", converter.__file__, self.source, self.output,
                   "--totalspineseg"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("private-", result.stdout + result.stderr)
        text = self.output.read_text()
        self.assertNotIn("private-", text)
        self.assertEqual(self.output.stat().st_mode & 0o077, 0)
        model = json.loads(text)
        self.assertEqual(set(model), {"format", "layers"})
        self.assertEqual(model["format"], "spine-model-v1")
        self.assertEqual(len(model["layers"]), 4)
        for layer, expected in zip(model["layers"], [12, 12, 10, 6]):
            self.assertEqual(set(layer), {"verts", "faces"})
            verts, faces = decode(layer)
            self.assertEqual(len(verts), expected)
            self.assertEqual(set(faces.ravel()), set(range(expected)))
            if expected == 12:
                # The two adjacent single-voxel objects share no triangle indices.
                self.assertTrue(((faces < 6).all(axis=1) | (faces >= 6).all(axis=1)).all())

    def test_reject_unsupported_data(self):
        self.source.write_bytes(b"private-data")
        self.rejected()
        self.write(scale=2)
        self.assertIn("unscaled", self.rejected())
        for n in (3, 10, 51, 62, 101):
            self.labels[1, 1, 1] = n
            self.labels[2, 2, 2] = 11
            self.write()
            self.assertIn("Unknown", self.rejected("--totalspineseg"))
        for data in (np.zeros((4, 4, 4), dtype=np.uint8),
                     np.ones((4, 4, 4), dtype=np.uint8),
                     np.ones((4, 4, 4), dtype=np.float32),
                     np.zeros((4, 4, 4, 2), dtype=np.int16)):
            self.labels = data
            self.write()
            self.rejected()
        self.assertFalse(self.output.exists())

    def test_limits_and_private_destinations(self):
        self.write()
        for setting in ("MAX_SIDE", "MAX_VOXELS", "MAX_INPUT_BYTES", "MAX_VERTICES",
                        "MAX_TRIANGLES", "MAX_LAYER_BYTES"):
            with self.subTest(setting=setting), patch.object(converter, setting, 1):
                self.rejected()
                self.assertFalse(self.output.exists())
        self.output.write_bytes(b"keep")
        self.rejected()
        self.assertEqual(self.output.read_bytes(), b"keep")
        self.rejected(output=self.root / "invalid.json")
        repo = self.root / "repo"
        repo.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(repo, target_is_directory=True)
        with patch.object(private_output, "REPO", repo):
            for dest in (repo, alias):
                self.assertIn("outside", self.rejected(output=dest / self.output.name))
                self.assertFalse((dest / self.output.name).exists())
        (repo / ".git").touch()  # A linked worktree uses a file.
        (repo / "sub").mkdir()
        target = alias / "sub" / self.output.name
        self.assertIn("Git", self.rejected(output=target))
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
