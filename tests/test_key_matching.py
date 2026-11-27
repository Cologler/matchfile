"""Verify key matching directly, without configuration parsing or file reads."""

from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from matchfile.key_matching import KeyMatcher, MatchPart, MatchWith, match_text


@pytest.mark.parametrize(
    ('method', 'pattern', 'value', 'ignorecase', 'expected'),
    [
        (MatchWith.EQUAL, 'sample.txt', 'sample.txt', False, True),
        (MatchWith.EQUAL, '*.txt', 'sample.txt', False, False),
        (MatchWith.EQUAL, 'SAMPLE.TXT', 'sample.txt', False, False),
        (MatchWith.EQUAL, 'SAMPLE.TXT', 'sample.txt', True, True),
        (MatchWith.REGEX, r'.*\.txt', 'sample.txt', False, True),
        (MatchWith.REGEX, r'\.txt', 'sample.txt', False, False),
        (MatchWith.REGEX, r'.*\.TXT', 'sample.txt', False, False),
        (MatchWith.REGEX, r'.*\.TXT', 'sample.txt', True, True),
        (MatchWith.GLOB, '*.txt', 'sample.txt', False, True),
        (MatchWith.GLOB, '*.txt', 'dir/sample.txt', False, False),
        (MatchWith.GLOB, 'dir/*.txt', 'dir/sub/sample.txt', False, False),
        (MatchWith.GLOB, '**/*.txt', 'dir/sub/sample.txt', False, True),
        (MatchWith.GLOB, '**/*.txt', 'sample.txt', False, True),
        (MatchWith.GLOB, '**/*.txt', '/sample.txt', False, True),
        (MatchWith.GLOB, '**/*.txt', '/dir/sample.txt', False, True),
        (MatchWith.GLOB, '**/*.txt', 'C:/sample.txt', False, True),
        (MatchWith.GLOB, '**/*.txt', '/sample.bin', False, False),
        (MatchWith.GLOB, '**/*.TXT', '/sample.txt', False, False),
        (MatchWith.GLOB, '**/*.TXT', '/sample.txt', True, True),
        (MatchWith.GLOB, '**/cache/*.tmp', '/cache/a.tmp', False, True),
        (MatchWith.GLOB, '**/cache/*.tmp', '/data/cache/a.tmp', False, True),
        (MatchWith.GLOB, '**/cache/*.tmp', '/mycache/a.tmp', False, False),
        (MatchWith.GLOB, '**/cache/*.tmp', '/cache/sub/a.tmp', False, False),
        (MatchWith.GLOB, '**/**/sample.txt', '/sample.txt', False, True),
        (MatchWith.GLOB, '*.txt', '/sample.txt', False, False),
        (MatchWith.GLOB, '*.TXT', 'sample.txt', False, False),
        (MatchWith.GLOB, '*.TXT', 'sample.txt', True, True),
        (MatchWith.GLOB, '*', '.hidden', False, True),
        (MatchWith.GLOB, 'file?.[ch]', 'file1.c', False, True),
        (MatchWith.WILDCARD, '*.txt', 'dir/sub/sample.txt', False, True),
        (MatchWith.WILDCARD, 'dir/*.txt', 'dir/sub/sample.txt', False, True),
        (MatchWith.WILDCARD, '*.TXT', 'sample.txt', False, False),
        (MatchWith.WILDCARD, '*.TXT', 'sample.txt', True, True),
        (MatchWith.WILDCARD, 'file?.[ch]', 'file1.c', False, True),
        (MatchWith.EQUAL, '', '', False, True),
        (MatchWith.REGEX, '', '', False, True),
        (MatchWith.REGEX, '', 'sample.txt', False, False),
        (MatchWith.EQUAL, 'sample.txt', 'sample.txt\n', False, False),
    ],
)
def test_key_matcher(method: MatchWith, pattern: str, value: str, ignorecase: bool, expected: bool) -> None:
    matcher = KeyMatcher(pattern, method, ignorecase)
    assert matcher.matches(value) is expected


@pytest.mark.parametrize('path_type', [PurePosixPath, PureWindowsPath])
@pytest.mark.parametrize(
    ('part', 'expected'),
    [
        (MatchPart.NAME, 'archive.tar.gz'),
        (MatchPart.STEM, 'archive.tar'),
        (MatchPart.EXT, '.gz'),
    ],
)
def test_path_parts(path_type: type[PurePosixPath | PureWindowsPath], part: MatchPart, expected: str) -> None:
    assert match_text(path_type('data/archive.tar.gz'), part) == expected


def test_absolute_path_text() -> None:
    assert match_text(PurePosixPath('/data/archive.tar.gz'), MatchPart.PATH) == '/data/archive.tar.gz'
    assert match_text(PureWindowsPath('C:/data/archive.tar.gz'), MatchPart.PATH) == 'C:/data/archive.tar.gz'


def test_relative_path_becomes_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert match_text(Path('data/sample.txt'), MatchPart.PATH) == (tmp_path / 'data/sample.txt').as_posix()


@pytest.mark.parametrize(('name', 'stem', 'ext'), [('README', 'README', ''), ('.env', '.env', '')])
def test_names_without_extension(name: str, stem: str, ext: str) -> None:
    assert match_text(PurePosixPath(name), MatchPart.STEM) == stem
    assert match_text(PurePosixPath(name), MatchPart.EXT) == ext


def test_path_glob_matches_posix_root_files() -> None:
    txt_matcher = KeyMatcher('**/*.txt', MatchWith.GLOB)
    cache_matcher = KeyMatcher('**/cache/*.tmp', MatchWith.GLOB)
    assert txt_matcher.matches(match_text(PurePosixPath('/sample.txt'), MatchPart.PATH))
    assert cache_matcher.matches(match_text(PurePosixPath('/cache/a.tmp'), MatchPart.PATH))
    assert not cache_matcher.matches(match_text(PurePosixPath('/mycache/a.tmp'), MatchPart.PATH))
