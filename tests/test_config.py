"""Verify configuration-to-object conversion without matching files."""

import pytest

from matchfile.config import RuleConfig, RuleEntry, parse_config, parse_match_options
from matchfile.key_matching import KeyMatcher, MatchOptions, MatchPart, MatchWith
from matchfile.rules import AllRule, BoolRule, SizeRule


@pytest.mark.parametrize(
    ('parameter', 'expected'),
    [
        ({}, MatchOptions()),
        ({'match_part': 'path'}, MatchOptions(match_part=MatchPart.PATH)),
        ({'match_part': 'stem'}, MatchOptions(match_part=MatchPart.STEM)),
        ({'match_part': 'ext'}, MatchOptions(match_part=MatchPart.EXT)),
        ({'match_with': 'regex'}, MatchOptions(match_with=MatchWith.REGEX)),
        ({'match_with': 'glob'}, MatchOptions(match_with=MatchWith.GLOB)),
        ({'match_with': 'wildcard'}, MatchOptions(match_with=MatchWith.WILDCARD)),
        ({'ignorecase': True}, MatchOptions(ignorecase=True)),
        (
            {'match_part': 'stem', 'match_with': 'glob', 'ignorecase': True},
            MatchOptions(MatchPart.STEM, MatchWith.GLOB, True),
        ),
    ],
)
def test_parse_match_options(parameter: object, expected: MatchOptions) -> None:
    assert parse_match_options(parameter) == expected


@pytest.mark.parametrize(
    ('parameter', 'error'),
    [
        (None, TypeError),
        ([], TypeError),
        ('name', TypeError),
        ({'match_part': 'stmt'}, ValueError),
        ({'match_part': 'unknown'}, ValueError),
        ({'match_part': None}, TypeError),
        ({'match_part': 3}, TypeError),
        ({'match_with': 'unknown'}, ValueError),
        ({'match_with': []}, TypeError),
        ({'ignorecase': 'false'}, TypeError),
        ({'ignorecase': 0}, TypeError),
        ({'ignorecase': None}, TypeError),
        ({'unknown': True}, ValueError),
    ],
)
def test_invalid_match_options(parameter: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        parse_match_options(parameter)


def test_parse_config_defaults() -> None:
    expected = RuleConfig(
        MatchOptions(),
        (RuleEntry(KeyMatcher('sample.txt'), AllRule((SizeRule(3),))),),
    )
    assert parse_config({'rules': {'sample.txt': {'size': 3}}}) == expected


def test_parse_config_with_options() -> None:
    options = MatchOptions(MatchPart.NAME, MatchWith.GLOB, True)
    expected = RuleConfig(
        options,
        (
            RuleEntry(KeyMatcher('*.TXT', MatchWith.GLOB, True), SizeRule(3)),
            RuleEntry(KeyMatcher('readme.*', MatchWith.GLOB, True), BoolRule(True)),
        ),
    )
    assert (
        parse_config(
            {
                'config': {'match_part': 'name', 'match_with': 'glob', 'ignorecase': True},
                'rules': {'*.TXT': 3, 'readme.*': None},
            }
        )
        == expected
    )


@pytest.mark.parametrize(
    ('parameter', 'error'),
    [
        (None, TypeError),
        ([], TypeError),
        ({}, ValueError),
        ({'config': {}}, ValueError),
        ({'sample.txt': None}, ValueError),
        ({'rules': None}, TypeError),
        ({'rules': []}, TypeError),
        ({'config': None, 'rules': {}}, TypeError),
        ({'config': {}, 'rules': {}, 'unknown': 3}, ValueError),
        ({'rules': {3: None}}, TypeError),
        ({'rules': {'sample.txt': {'unknown': None}}}, ValueError),
    ],
)
def test_invalid_config(parameter: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        parse_config(parameter)


def test_invalid_regex_is_configuration_error() -> None:
    with pytest.raises(ValueError, match='Invalid regex pattern'):
        parse_config({'config': {'match_with': 'regex'}, 'rules': {'[': None}})
