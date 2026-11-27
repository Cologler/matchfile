"""Verify predicate and pipeline modes without touching user files."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from matchfile.cli import app
from matchfile.config import MatchOptionsData, RuleConfigData

SHA1 = 'a9993e364706816aba3e25717850c26c9cd0d89d'


def _write_config(path: Path, rules: dict[str, object], options: MatchOptionsData | None = None) -> None:
    data: RuleConfigData = {'rules': rules}

    if options is not None:
        data['config'] = options

    path.write_text(json.dumps(data), encoding='utf-8')


@pytest.mark.parametrize(('rule', 'exit_code'), [(None, 0), ({'sha1': SHA1}, 0), (4, 1)])
def test_predicate(tmp_path: Path, rule: object, exit_code: int) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: rule})
    result = CliRunner().invoke(app, ['-r', str(config), str(path)])
    assert result.exit_code == exit_code
    assert result.output == ''


def test_multiple_configs_use_or(tmp_path: Path) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    first = tmp_path / 'first.json'
    second = tmp_path / 'second.json'
    _write_config(first, {path.name: 4})
    _write_config(second, {path.name: {'sha1': SHA1}})
    result = CliRunner().invoke(app, ['--rule', str(first), '-r', str(second), str(path)])
    assert result.exit_code == 0
    assert result.output == ''


def test_pipeline_preserves_matching_paths(tmp_path: Path) -> None:
    first = tmp_path / 'first file.txt'
    second = tmp_path / 'second.txt'
    third = tmp_path / 'third.txt'
    first.write_bytes(b'abc')
    second.write_bytes(b'wrong')
    third.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {first.name: {'sha1': SHA1}, second.name: 3, third.name: 3})
    result = CliRunner().invoke(
        app,
        ['-r', str(config)],
        input=f'{first}\r\n\n{second}\n{tmp_path}\n{third}\n',
    )
    assert result.exit_code == 0
    assert result.output == f'{first}\n{third}\n'


def test_pipeline_without_matches(tmp_path: Path) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {})
    result = CliRunner().invoke(app, ['-r', str(config)], input=f'{tmp_path / "missing.txt"}\n')
    assert result.exit_code == 1
    assert result.output == ''


@pytest.mark.parametrize('content', ['{', '[]', 'null', '{"sample.txt": null}'])
def test_invalid_config(tmp_path: Path, content: str) -> None:
    config = tmp_path / 'rules.json'
    config.write_text(content, encoding='utf-8')
    result = CliRunner().invoke(app, ['-r', str(config)], input='')
    assert result.exit_code == 2
    assert 'rule' in result.output.lower()


def test_hash_read_error(tmp_path: Path) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: {'sha1': SHA1}})

    with patch('matchfile.cli.matches_file', side_effect=PermissionError('Read denied')):
        result = CliRunner().invoke(app, ['-r', str(config), str(path)])

    assert result.exit_code == 2
    assert 'Cannot match' in result.output


@pytest.mark.parametrize(
    ('parameter', 'message'),
    [
        ('invalid', 'Unsupported bare hash length'),
        ([None, 'invalid'], 'Unsupported bare hash length'),
        ({'unknown': None}, 'Unknown rule name'),
        ({'size': '3'}, 'expects an integer'),
        ({'sha1': None}, 'expects a string'),
        (3.0, 'Unsupported rule parameter type'),
        ([None, {'unknown': None}], 'Unknown rule name'),
    ],
)
def test_invalid_rule_content(tmp_path: Path, parameter: object, message: str) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {'sample.txt': parameter})
    result = CliRunner().invoke(app, ['-r', str(config)], input='')
    assert result.exit_code == 2
    assert result.stdout == ''
    assert 'rules.json' in result.stderr
    assert message in result.stderr


@pytest.mark.parametrize(
    ('options', 'pattern'),
    [
        ({'match_with': 'glob', 'ignorecase': True}, '*.TXT'),
        ({'match_part': 'stem', 'match_with': 'regex'}, 'sample'),
        ({'match_part': 'ext'}, '.txt'),
        ({'match_part': 'path', 'match_with': 'regex'}, r'.*/sample\.txt'),
    ],
)
def test_configured_key_matching(tmp_path: Path, options: MatchOptionsData, pattern: str) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {pattern: {'size': 3}}, options)
    result = CliRunner().invoke(app, ['-r', str(config), str(path)])
    assert result.exit_code == 0
    assert result.output == ''


def test_glob_pipeline(tmp_path: Path) -> None:
    selected = tmp_path / 'sample.TXT'
    rejected = tmp_path / 'sample.bin'
    selected.write_bytes(b'abc')
    rejected.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': None}, {'match_with': 'glob', 'ignorecase': True})
    result = CliRunner().invoke(app, ['-r', str(config)], input=f'{rejected}\n{selected}\n')
    assert result.exit_code == 0
    assert result.output == f'{selected}\n'


@pytest.mark.parametrize(
    'options',
    [
        {'match_part': 'unknown'},
        {'match_with': 'unknown'},
        {'ignorecase': 'false'},
        {'unknown': True},
        {'match_with': 'regex'},
    ],
)
def test_invalid_matching_settings(tmp_path: Path, options: object) -> None:
    config = tmp_path / 'rules.json'
    config.write_text(json.dumps({'config': options, 'rules': {'[': None}}), encoding='utf-8')
    result = CliRunner().invoke(app, ['-r', str(config)], input='')
    assert result.exit_code == 2
    assert result.stdout == ''
    assert 'rules.json' in result.stderr
