"""Non-destructive YAML exports, shared between the desktop and terminal."""
from __future__ import annotations

from itertools import count
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


def save_output(path: Path, content: bytes, *, overwrite: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        # Only the explicit build --overwrite path replaces an existing export.
        tmp = NamedTemporaryFile(dir=path.parent, delete=False)
        temp = Path(tmp.name)
        try:
            with tmp:
                tmp.write(content)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return path

    # Exclusive creation also handles simultaneous exports from different windows.
    match = re.fullmatch(r"(.+) \((\d{1,9})\)", path.stem)
    stem, number = (match[1], int(match[2]) + 1) if match else (path.stem, 2)
    candidate = path
    for index in count(number):
        try:
            out = open(candidate, "xb", opener=_private_opener)
        except FileExistsError:
            candidate = path.with_name(f"{stem} ({index}){path.suffix}")
            continue
        try:
            with out:
                out.write(content)
        except OSError:
            candidate.unlink(missing_ok=True)
            raise
        return candidate


def _private_opener(path, flags):
    return os.open(path, flags, 0o600)
