"""Shared destination checks and exclusive writes for private study data."""

import json
import os
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class Rejected(ValueError):
    """Only fixed messages, never patient fields, paths or parser errors."""


def require(condition, message):
    if not condition:
        raise Rejected(message)


def destination(path, *, source_folder=None):
    """Resolve the parent first so a symlink cannot disguise a checkout."""
    require(path.name not in ("", ".", ".."), "Specify a new output name.")
    require(path.parent.is_dir(), "Create the parent output folder first.")
    parent = path.parent.resolve(strict=True)
    for ancestor in (parent, *parent.parents):
        require(
            not ancestor.samefile(REPO) and not os.path.lexists(ancestor / ".git"),
            "Keep outputs outside the application and all Git checkouts.",
        )
        if source_folder is not None:
            require(
                not ancestor.samefile(source_folder), "Choose a destination outside the input folder."
            )
    target = parent / path.name
    require(not os.path.lexists(target), "Output already exists. Choose a new name.")
    return target


@contextmanager
def new_file(target, *, binary=False):
    """Open exclusively even if another writer raced the initial path check."""
    fd = os.open(target, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb" if binary else "w", encoding=None if binary else "ascii") as stream:
            yield stream
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def write_json(target, payload):
    with new_file(target) as stream:
        json.dump(payload, stream, separators=(",", ":"), allow_nan=False)
