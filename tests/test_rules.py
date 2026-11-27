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
        ({'size': 3, 'sha1': 'a' * 40}, AllRule((SizeRule(3), HashRule('sha1', 'a' * 40)))),
        ({'sha1': 'a' * 40, 'size': 3}, AllRule((SizeRule(3), HashRule('sha1', 'a' * 40)))),
        ([3, {'sha1': 'a' * 40}], AnyRule((SizeRule(3), AllRule((HashRule('sha1', 'a' * 40),))))),
        ([[3], [None]], AnyRule((AnyRule((SizeRule(3),)), AnyRule((BoolRule(True),))))),
    ],
)
def test_create_rule(parameter: object, expected: Rule) -> None:
    assert create_rule(parameter) == expected


@pytest.mark.parametrize(('length', 'name'), [(32, 'md5'), (40, 'sha1'), (64, 'sha256')])
@pytest.mark.parametrize('characters', ['0123456789abcdef', '0123456789ABCDEF', 'aBcDeF'])
@pytest.mark.parametrize('named', [False, True])
def test_hash_conversion(length: int, name: str, characters: str, named: bool) -> None:
    value = (characters * length)[:length]
    expected = HashRule(name, value)
    assert create_rule({name: value} if named else value) == (AllRule((expected,)) if named else expected)


@pytest.mark.parametrize(('length', 'name'), [(32, 'md5'), (40, 'sha1'), (64, 'sha256')])
@pytest.mark.parametrize('length_delta', [-1, 1])
def test_invalid_named_hash_length(length: int, name: str, length_delta: int) -> None:
    with pytest.raises(ValueError, match=f'expects exactly {length} hexadecimal characters'):
        create_rule({name: 'a' * (length + length_delta)})


@pytest.mark.parametrize(
    ('name', 'length'),
    [('md5', 40), ('md5', 64), ('sha1', 32), ('sha1', 64), ('sha256', 32), ('sha256', 40)],
)
def test_named_hash_length_must_match_algorithm(name: str, length: int) -> None:
    with pytest.raises(ValueError, match='expects exactly'):
        create_rule({name: 'a' * length})


@pytest.mark.parametrize('name', ['md5', 'sha1', 'sha256'])
def test_empty_named_hash_is_configuration_error(name: str) -> None:
    with pytest.raises(ValueError, match='expects exactly'):
        create_rule({name: ''})


@pytest.mark.parametrize(('length', 'name'), [(32, 'md5'), (40, 'sha1'), (64, 'sha256')])
@pytest.mark.parametrize('character', ['g', 'G', ' ', '\t', '\n', '\r', '\x00', '\u00e9', '\uff11', '\uff21'])
@pytest.mark.parametrize('position', [0, -1])
@pytest.mark.parametrize('named', [False, True])
def test_invalid_hash_characters(length: int, name: str, character: str, position: int, named: bool) -> None:
    characters = list('a' * length)
    characters[position] = character
    value = ''.join(characters)

    with pytest.raises(ValueError, match=f'expects exactly {length} hexadecimal characters'):
        create_rule({name: value} if named else value)


@pytest.mark.parametrize('parameter', [[None, 'g' * 32], [None, {'sha1': 'a' * 32}], [[{'sha256': 'g' * 64}]]])
def test_nested_invalid_hash_is_configuration_error(parameter: object) -> None:
    with pytest.raises(ValueError, match='hexadecimal characters'):
        create_rule(parameter)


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
        {'sha1': 'a' * 40, 'unknown': None},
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
