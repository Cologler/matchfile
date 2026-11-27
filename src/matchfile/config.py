"""Parse configuration documents separately from matching files."""

from dataclasses import dataclass
from enum import StrEnum
from typing import NotRequired, TypedDict, cast

from .key_matching import KeyMatcher, MatchOptions, MatchPart, MatchWith
from .rules import Rule, create_rule


class MatchOptionsData(TypedDict, total=False):
    match_part: str
    match_with: str
    ignorecase: bool


class RuleConfigData(TypedDict):
    config: NotRequired[MatchOptionsData]
    rules: dict[str, object]


@dataclass(frozen=True)
class RuleEntry:
    matcher: KeyMatcher
    rule: Rule


@dataclass(frozen=True)
class RuleConfig:
    options: MatchOptions
    entries: tuple[RuleEntry, ...]


def _choice[T: StrEnum](value: object, name: str, choices: type[T]) -> T:
    if not isinstance(value, str):
        raise TypeError(f'{name} expects a string, got {type(value).__name__}.')

    try:
        return choices(value)
    except ValueError as exc:
        raise ValueError(f'Unknown {name}: {value!r}.') from exc


def parse_match_options(value: object) -> MatchOptions:
    """Validate settings and apply explicit platform-independent defaults."""

    if not isinstance(value, dict):
        raise TypeError('config must be a JSON object.')

    for name in value:
        if name not in ('match_part', 'match_with', 'ignorecase'):
            raise ValueError(f'Unknown matching option: {name!r}.')

    data = cast(MatchOptionsData, value)
    part = _choice(data.get('match_part', 'name'), 'match_part', MatchPart)
    method = _choice(data.get('match_with', 'equal'), 'match_with', MatchWith)
    ignorecase = data.get('ignorecase', False)

    if not isinstance(ignorecase, bool):
        raise TypeError(f'ignorecase expects a boolean, got {type(ignorecase).__name__}.')

    return MatchOptions(part, method, ignorecase)


def parse_config(value: object) -> RuleConfig:
    """Parse a config/rules document and compile its key patterns eagerly."""

    if not isinstance(value, dict):
        raise TypeError('Configuration must be a JSON object.')

    for name in value:
        if name not in ('config', 'rules'):
            raise ValueError(f'Unknown configuration field: {name!r}.')

    if 'rules' not in value:
        raise ValueError("Configuration requires a 'rules' mapping.")

    data = cast(RuleConfigData, value)
    options = parse_match_options(data.get('config', {}))
    parameters = data['rules']

    if not isinstance(parameters, dict):
        raise TypeError('rules must be a JSON object.')

    entries: list[RuleEntry] = []

    for pattern, parameter in parameters.items():
        if not isinstance(pattern, str):
            raise TypeError('Rule keys must be strings.')

        matcher = KeyMatcher(pattern, options.match_with, options.ignorecase)
        entries.append(RuleEntry(matcher, create_rule(parameter)))

    return RuleConfig(options, tuple(entries))
