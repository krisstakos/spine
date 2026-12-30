"""Shared guards for command-line jobs that generate sensitive files."""

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class Rejected(ValueError):
    """A fixed diagnostic safe for display."""


def check(condition, message):
    if not condition:
        raise Rejected(message)


def new_run(path):
    """Create one new private directory. Never reuse an earlier run."""
    parent = path.parent.resolve(strict=True)
    check(path.name not in ("", ".", ".."), "Specify a new output directory.")
    for ancestor in (parent, *parent.parents):
        check(
            not ancestor.samefile(REPO) and not os.path.lexists(ancestor / ".git"),
            "Keep outputs outside the application and all Git checkouts.",
        )
    root = parent / path.name
    check(not os.path.lexists(root), "Output already exists. Choose a new directory.")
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
