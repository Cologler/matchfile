"""Verify predicate and pipeline modes without touching user files."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from matchfile.cli import app

SHA1 = 'a9993e364706816aba3e25717850c26c9cd0d89d'


@pytest.mark.parametrize(('rule', 'exit_code'), [(None, 0), ({'sha1': SHA1}, 0), (4, 1)])
def test_predicate(tmp_path: Path, rule: object, exit_code: int) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    config.write_text(json.dumps({path.name: rule}), encoding='utf-8')
    result = CliRunner().invoke(app, ['-r', str(config), str(path)])
    assert result.exit_code == exit_code
    assert result.output == ''


def test_multiple_configs_use_or(tmp_path: Path) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    first = tmp_path / 'first.json'
    second = tmp_path / 'second.json'
    first.write_text(json.dumps({path.name: 4}), encoding='utf-8')
    second.write_text(json.dumps({path.name: {'sha1': SHA1}}), encoding='utf-8')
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
    config.write_text(json.dumps({first.name: {'sha1': SHA1}, second.name: 3, third.name: 3}), encoding='utf-8')
    result = CliRunner().invoke(
        app,
        ['-r', str(config)],
        input=f'{first}\r\n\n{second}\n{tmp_path}\n{third}\n',
    )
    assert result.exit_code == 0
    assert result.output == f'{first}\n{third}\n'


def test_pipeline_without_matches(tmp_path: Path) -> None:
    config = tmp_path / 'rules.json'
    config.write_text('{}', encoding='utf-8')
    result = CliRunner().invoke(app, ['-r', str(config)], input=f'{tmp_path / "missing.txt"}\n')
    assert result.exit_code == 1
    assert result.output == ''


@pytest.mark.parametrize('content', ['{', '[]', 'null'])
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
    config.write_text(json.dumps({path.name: {'sha1': SHA1}}), encoding='utf-8')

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
    config.write_text(json.dumps({'sample.txt': parameter}), encoding='utf-8')
    result = CliRunner().invoke(app, ['-r', str(config)], input='')
    assert result.exit_code == 2
    assert result.stdout == ''
    assert 'rules.json' in result.stderr
    assert message in result.stderr
