"""Shared guards for command-line jobs that generate sensitive files."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from private_output import Rejected, destination
from private_output import require as check

__all__ = ["Rejected", "check", "configure", "new_run"]


def new_run(path):
    """Create one new private directory. Never reuse an earlier run."""
    root = destination(path)
    root.mkdir(mode=0o700)
    return root


def configure(root):
    """Set up CPU inference before importing PyTorch or nnU-Net."""
    for key, subdir in {
        "nnUNet_raw": "raw",
        "nnUNet_preprocessed": "prepro",
        "nnUNet_results": "results",
        "MPLCONFIGDIR": "mpl",
        "NUMBA_CACHE_DIR": "numba",
    }.items():
        os.environ[key] = str(root / subdir)
    os.environ.update(
        nnUNet_compile="False",
        MKL_NUM_THREADS="3",
        OMP_NUM_THREADS="3",
        OPENBLAS_NUM_THREADS="2",
        NUMBA_NUM_THREADS="2",
        ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS="3",
    )
