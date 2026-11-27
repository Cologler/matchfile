"""Verify parameter-to-rule conversion without matching files."""

import pytest

from matchfile.rules import AllRule, AnyRule, BoolRule, HashRule, Rule, SizeRule, create_rule


@pytest.mark.parametrize(
    ('parameter', 'expected'),
    [
        (None, BoolRule(True)),
        (3, SizeRule(3)),
        (-1, SizeRule(-1)),
        (True, SizeRule(1)),
        (False, SizeRule(0)),
        ([], AnyRule(())),
        ({}, AllRule(())),
        ({'size': 3}, AllRule((SizeRule(3),))),
        ({'md5': 'MD5-VALUE'}, AllRule((HashRule('md5', 'MD5-VALUE'),))),
        ({'sha1': 'SHA1-VALUE'}, AllRule((HashRule('sha1', 'SHA1-VALUE'),))),
        ({'sha256': 'SHA256-VALUE'}, AllRule((HashRule('sha256', 'SHA256-VALUE'),))),
        ({'sha1': 'x' * 32}, AllRule((HashRule('sha1', 'x' * 32),))),
        ({'size': 3, 'sha1': 'digest'}, AllRule((SizeRule(3), HashRule('sha1', 'digest')))),
        ({'sha1': 'digest', 'size': 3}, AllRule((SizeRule(3), HashRule('sha1', 'digest')))),
        ([3, {'sha1': 'digest'}], AnyRule((SizeRule(3), AllRule((HashRule('sha1', 'digest'),))))),
        ([[3], [None]], AnyRule((AnyRule((SizeRule(3),)), AnyRule((BoolRule(True),))))),
    ],
)
def test_create_rule(parameter: object, expected: Rule) -> None:
    assert create_rule(parameter) == expected


@pytest.mark.parametrize(('length', 'name'), [(32, 'md5'), (40, 'sha1'), (64, 'sha256')])
def test_legacy_string_conversion(length: int, name: str) -> None:
    value = 'A' * length
    assert create_rule(value) == HashRule(name, value)


@pytest.mark.parametrize(
    'parameter', ['', 'invalid', 'x' * 31, 'x' * 33, 'x' * 39, 'x' * 41, 'x' * 63, 'x' * 65, [None, 'invalid']]
)
def test_invalid_bare_hash_is_configuration_error(parameter: object) -> None:
    with pytest.raises(ValueError, match='Unsupported bare hash length'):
        create_rule(parameter)


@pytest.mark.parametrize(
    'parameter',
    [
        {'unknown': None},
        {'': 3},
        {'SHA1': 'digest'},
        {'sha1': 'digest', 'unknown': None},
        [None, {'unknown': None}],
        [{'size': 3}, [{'unknown': 1}]],
    ],
)
def test_unknown_rule_name_is_configuration_error(parameter: object) -> None:
    with pytest.raises(ValueError, match='Unknown rule name'):
        create_rule(parameter)


@pytest.mark.parametrize('parameter', [None, '3', 3.0, True, False, [], {}])
def test_invalid_size_parameter_type(parameter: object) -> None:
    with pytest.raises(ValueError, match="Rule 'size' expects an integer"):
        create_rule({'size': parameter})


@pytest.mark.parametrize('name', ['md5', 'sha1', 'sha256'])
@pytest.mark.parametrize('parameter', [None, 3, 3.0, True, [], {}, ['digest']])
def test_invalid_hash_parameter_type(name: str, parameter: object) -> None:
    with pytest.raises(ValueError, match=f"Rule '{name}' expects a string"):
        create_rule({name: parameter})


@pytest.mark.parametrize('parameter', [3.0, (), b'digest', set()])
def test_unsupported_parameter_type(parameter: object) -> None:
    with pytest.raises(ValueError, match='Unsupported rule parameter type'):
        create_rule(parameter)


@pytest.mark.parametrize('parameter', [[None, 3.0], [None, {'size': '3'}], [[{'sha1': None}]]])
def test_nested_invalid_parameter_type(parameter: object) -> None:
    with pytest.raises(ValueError):
        create_rule(parameter)
