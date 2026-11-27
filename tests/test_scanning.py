"""Verify directory enumeration independently of rule matching."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from matchfile.scanning import scan_files


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    root = tmp_path / 'scan'
    (root / 'sub' / 'deep').mkdir(parents=True)
    (root / 'root.txt').write_bytes(b'abc')
    (root / '.hidden').write_bytes(b'abc')
    (root / 'sub' / 'child.txt').write_bytes(b'abc')
    (root / 'sub' / 'deep' / 'leaf.txt').write_bytes(b'abc')
    return root


@pytest.mark.parametrize(
    ('max_depth', 'expected'),
    [
        (0, {'root.txt', '.hidden'}),
        (1, {'root.txt', '.hidden', 'sub/child.txt'}),
        (2, {'root.txt', '.hidden', 'sub/child.txt', 'sub/deep/leaf.txt'}),
        (None, {'root.txt', '.hidden', 'sub/child.txt', 'sub/deep/leaf.txt'}),
    ],
)
def test_scan_depth(tree: Path, max_depth: int | None, expected: set[str]) -> None:
    assert {path.relative_to(tree).as_posix() for path in scan_files(tree, max_depth)} == expected


def test_default_depth_does_not_open_subdirectories(tree: Path) -> None:
    with patch('matchfile.scanning.os.scandir', wraps=os.scandir) as scandir:
        assert {path.name for path in scan_files(tree)} == {'root.txt', '.hidden'}
        scandir.assert_called_once_with(tree)


def test_invalid_depth(tree: Path) -> None:
    with pytest.raises(ValueError, match='max_depth'):
        list(scan_files(tree, -1))


def test_directory_error_propagates(tree: Path) -> None:
    with (
        patch('matchfile.scanning.os.scandir', side_effect=PermissionError('Read denied')),
        pytest.raises(PermissionError),
    ):
        list(scan_files(tree))


def test_directory_junctions_are_not_entered(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, 'is_junction', lambda path: path == tree / 'sub')
    assert {path.name for path in scan_files(tree, None)} == {'root.txt', '.hidden'}


def test_on_directory_tracks_scanned_directories(tree: Path) -> None:
    seen: list[Path] = []
    list(scan_files(tree, None, on_directory=seen.append))
    assert set(seen) == {tree, tree / 'sub', tree / 'sub' / 'deep'}
