"""Enumerate files lazily with an explicit directory-depth limit."""

import os
from collections.abc import Callable, Iterator
from pathlib import Path


def scan_files(
        root: Path,
        max_depth: int | None = 0,
        *,
        on_directory: Callable[[Path], None] | None = None,
    ) -> Iterator[Path]:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    """Yield files below root; depth zero includes only root's direct files."""

    if max_depth is not None and max_depth < 0:
        raise ValueError('max_depth must be non-negative or None.')

    pending = [(root, 0)]

    while pending:
        directory, depth = pending.pop()

        if on_directory is not None:
            on_directory(directory)

        with os.scandir(directory) as entries:
            for entry in entries:
                candidate = Path(entry.path)

                if entry.is_file():
                    yield candidate
                elif (
                    (max_depth is None or depth < max_depth)
                    and entry.is_dir(follow_symlinks=False)
                    and not candidate.is_junction()
                ):
                    # Do not enter directory links or junctions, which can create traversal cycles.
                    pending.append((candidate, depth + 1))
