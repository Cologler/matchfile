"""Compile key patterns and select the part of a path to match."""

import fnmatch
import glob
import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePath


class MatchPart(StrEnum):
    NAME = 'name'
    PATH = 'path'
    STEM = 'stem'
    EXT = 'ext'


class MatchWith(StrEnum):
    EQUAL = 'equal'
    REGEX = 'regex'
    GLOB = 'glob'
    WILDCARD = 'wildcard'


@dataclass(frozen=True)
class MatchOptions:
    match_part: MatchPart = MatchPart.NAME
    match_with: MatchWith = MatchWith.EQUAL
    ignorecase: bool = False


def _translate_glob(pattern: str) -> str:
    source = glob.translate(pattern, recursive=True, include_hidden=True, seps='/')

    if pattern.startswith('**/'):
        # Match POSIX root-level paths (e.g. '/sample.txt') as well as nested and drive paths.
        rooted = glob.translate(f'/{pattern}', recursive=True, include_hidden=True, seps='/')
        return f'(?:{source}|{rooted})'

    return source


@dataclass(frozen=True)
class KeyMatcher:
    pattern: str
    method: MatchWith = MatchWith.EQUAL
    ignorecase: bool = False
    _regex: re.Pattern[str] | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        match self.method:
            case MatchWith.EQUAL:
                return
            case MatchWith.REGEX:
                source = self.pattern
            case MatchWith.GLOB:
                # Match existing path strings consistently across operating systems.
                source = _translate_glob(self.pattern)
            case MatchWith.WILDCARD:
                source = fnmatch.translate(self.pattern)
            case _:
                raise ValueError(f'Unknown match_with: {self.method!r}.')

        try:
            compiled = re.compile(source, re.IGNORECASE if self.ignorecase else 0)
        except re.PatternError as exc:
            raise ValueError(f'Invalid {self.method} pattern {self.pattern!r}: {exc}') from exc

        object.__setattr__(self, '_regex', compiled)

    def matches(self, value: str) -> bool:
        if self.method == MatchWith.EQUAL:
            if self.ignorecase:
                return self.pattern.casefold() == value.casefold()

            return self.pattern == value

        assert self._regex is not None
        return self._regex.fullmatch(value) is not None


def match_text(path: PurePath, part: MatchPart) -> str:
    """Select a path part without opening the file."""
    match part:
        case MatchPart.NAME:
            return path.name
        case MatchPart.PATH:
            # Keep symlink spelling; only make relative native paths absolute.
            return path.as_posix() if path.is_absolute() else Path(path).absolute().as_posix()
        case MatchPart.STEM:
            return path.stem
        case MatchPart.EXT:
            return path.suffix

    raise ValueError(f'Unknown match_part: {part!r}.')
