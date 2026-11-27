"""Verify predicate and pipeline modes without touching user files."""

import errno
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import typer
from typer.testing import CliRunner

from matchfile.cli import app
from matchfile.config import MatchOptionsData, RuleConfigData

SHA1 = 'a9993e364706816aba3e25717850c26c9cd0d89d'


def _write_config(path: Path, rules: dict[str, object], options: MatchOptionsData | None = None) -> None:
    data: RuleConfigData = {'rules': rules}

    if options is not None:
        data['config'] = options

    path.write_text(json.dumps(data), encoding='utf-8')


def _stderr_text(stderr: str) -> str:
    lines = [line.strip('│').strip() for line in stderr.splitlines()]
    return ' '.join(line for line in lines if line)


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


@pytest.mark.parametrize('scan', [False, True])
@pytest.mark.parametrize('exit_zero', [False, True])
@pytest.mark.parametrize('has_match', [False, True])
def test_file_errors_do_not_stop_later_files(
        tmp_path: Path,
        scan: bool,
        exit_zero: bool,
        has_match: bool,
    ) -> None:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    paths = [tmp_path / name for name in ('before.txt', 'bad-first.txt', 'bad-second.txt', 'after.txt')]

    for path in paths:
        path.write_bytes(b'abc')

    config = tmp_path / 'rules.json'
    _write_config(config, {})
    arguments = ['-r', str(config)]

    if scan:
        arguments.extend(['--scan', str(tmp_path)])

    if exit_zero:
        arguments.append('--exit-zero')

    with (
        patch('matchfile.cli.scan_files', return_value=iter(paths)),
        patch(
            'matchfile.cli.matches_file',
            side_effect=[
                has_match,
                PermissionError('First read denied'),
                PermissionError('Second read denied'),
                has_match,
            ],
        ) as match_file,
    ):
        result = CliRunner().invoke(app, arguments, input=''.join(f'{path}\n' for path in paths))

    assert result.exit_code == 2
    assert [call.args[0] for call in match_file.call_args_list] == paths
    expected = [path.name if scan else str(path) for path in (paths[0], paths[3])]
    assert result.stdout == (''.join(f'{value}\n' for value in expected) if has_match else '')
    assert result.stderr == (
        f'Cannot match {paths[1]}: First read denied\nCannot match {paths[2]}: Second read denied\n'
    )


@pytest.mark.parametrize('scan', [False, True])
@pytest.mark.parametrize('exit_zero', [False, True])
def test_delete_errors_do_not_stop_later_files(
        tmp_path: Path,
        scan: bool,
        exit_zero: bool,
    ) -> None:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    paths = [tmp_path / name for name in ('before.txt', 'bad-first.txt', 'bad-second.txt', 'after.txt')]

    for path in paths:
        path.write_bytes(b'abc')

    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': 3}, {'match_with': 'glob'})
    arguments = ['-r', str(config), '--delete']

    if scan:
        arguments.extend(['--scan', str(tmp_path)])

    if exit_zero:
        arguments.append('--exit-zero')

    with (
        patch('matchfile.cli.scan_files', return_value=iter(paths)),
        patch.object(
            Path,
            'unlink',
            autospec=True,
            side_effect=[None, PermissionError('First delete denied'), PermissionError('Second delete denied'), None],
        ) as unlink,
    ):
        result = CliRunner().invoke(app, arguments, input=''.join(f'{path}\n' for path in paths))

    assert result.exit_code == 2
    assert [call.args[0] for call in unlink.call_args_list] == paths
    expected = [path.name if scan else str(path) for path in paths]
    assert result.stdout == ''.join(f'Deleting: {value}\n' for value in expected)
    assert result.stderr == (
        f'Cannot delete {paths[1]}: First delete denied\nCannot delete {paths[2]}: Second delete denied\n'
    )


@pytest.mark.parametrize(
    ('parameter', 'message'),
    [
        ('invalid', 'Unsupported bare hash length'),
        ([None, 'invalid'], 'Unsupported bare hash length'),
        ({'unknown': None}, 'Unknown rule name'),
        ({'size': '3'}, 'expects an integer'),
        ({'sha1': None}, 'expects a string'),
        ({'sha1': 'a' * 32}, 'expects exactly 40 hexadecimal characters'),
        ({'md5': 'g' * 32}, 'expects exactly 32 hexadecimal characters'),
        ('g' * 64, 'expects exactly 64 hexadecimal characters'),
        ([None, {'sha256': 'g' * 64}], 'expects exactly 64 hexadecimal characters'),
        (3.0, 'Unsupported rule parameter type'),
        (True, 'Unsupported rule parameter type'),
        (False, 'Unsupported rule parameter type'),
        ([None, False], 'Unsupported rule parameter type'),
        ([None, {'unknown': None}], 'Unknown rule name'),
    ],
)
def test_invalid_rule_content(tmp_path: Path, parameter: object, message: str) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {'sample.txt': parameter})
    result = CliRunner().invoke(app, ['-r', str(config)], input='', env={'COLUMNS': '400'})
    assert result.exit_code == 2
    assert result.stdout == ''
    stderr = _stderr_text(result.stderr)
    assert 'rules.json' in stderr
    assert message in stderr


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
    result = CliRunner().invoke(app, ['-r', str(config)], input='', env={'COLUMNS': '400'})
    assert result.exit_code == 2
    assert result.stdout == ''
    assert 'rules.json' in _stderr_text(result.stderr)


@pytest.fixture
def scan_tree(tmp_path: Path) -> Path:
    root = tmp_path / 'scan'
    (root / 'sub' / 'deep').mkdir(parents=True)
    (root / 'root.txt').write_bytes(b'abc')
    (root / 'root.bin').write_bytes(b'abc')
    (root / 'sub' / 'child.txt').write_bytes(b'abc')
    (root / 'sub' / 'deep' / 'leaf.txt').write_bytes(b'abc')
    return root


@pytest.mark.parametrize(
    ('options', 'expected'),
    [
        (['-s'], {'root.txt'}),
        (['--scan'], {'root.txt'}),
        (['-s', '-R'], {'root.txt', 'sub/child.txt', 'sub/deep/leaf.txt'}),
        (['--scan', '--recursive'], {'root.txt', 'sub/child.txt', 'sub/deep/leaf.txt'}),
        (['-s', '--max-depth', '0'], {'root.txt'}),
        (['-s', '--max-depth', '1'], {'root.txt', 'sub/child.txt'}),
        (['-s', '-R', '--max-depth', '1'], {'root.txt', 'sub/child.txt'}),
        (['-s', '--max-depth', '2'], {'root.txt', 'sub/child.txt', 'sub/deep/leaf.txt'}),
    ],
)
def test_scan_mode(scan_tree: Path, tmp_path: Path, options: list[str], expected: set[str]) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': {'size': 3}}, {'match_with': 'glob'})
    result = CliRunner().invoke(app, ['-r', str(config), *options, str(scan_tree)])
    assert result.exit_code == 0
    assert set(result.stdout.splitlines()) == expected
    assert result.stderr == ''


@pytest.mark.parametrize(
    ('options', 'target'),
    [
        (['-s'], 'file'),
        (['-s'], 'missing'),
        ([], 'directory'),
        (['-R'], 'file'),
        (['--max-depth', '1'], 'file'),
        (['-s', '--max-depth', '-1'], 'directory'),
    ],
)
def test_invalid_scan_options(tmp_path: Path, options: list[str], target: str) -> None:
    root = tmp_path / 'scan'
    root.mkdir()
    path = root / 'file.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {})
    arguments = ['-r', str(config), *options]

    if target == 'file':
        arguments.append(str(path))
    elif target == 'directory':
        arguments.append(str(root))

    result = CliRunner().invoke(app, arguments, input='')
    assert result.exit_code == 2
    assert result.stdout == ''


def test_scan_without_matches(scan_tree: Path, tmp_path: Path) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': 4}, {'match_with': 'glob'})
    result = CliRunner().invoke(app, ['-r', str(config), '-s', '-R', str(scan_tree)])
    assert result.exit_code == 1
    assert result.stdout == ''
    assert result.stderr == ''


def test_scan_matches_absolute_path_but_prints_relative(scan_tree: Path, tmp_path: Path) -> None:
    selected = scan_tree / 'sub' / 'child.txt'
    config = tmp_path / 'rules.json'
    _write_config(config, {selected.as_posix(): None}, {'match_part': 'path'})
    result = CliRunner().invoke(app, ['-r', str(config), '-s', '-R', str(scan_tree)])
    assert result.exit_code == 0
    assert result.stdout == 'sub/child.txt\n'


def test_relative_scan_root(scan_tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': None}, {'match_with': 'glob'})
    monkeypatch.chdir(scan_tree.parent)
    result = CliRunner().invoke(app, ['-r', str(config), '-s', scan_tree.name])
    assert result.exit_code == 0
    assert result.stdout == 'root.txt\n'


def test_scan_error_is_reported(scan_tree: Path, tmp_path: Path) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {})

    with patch('matchfile.scanning.os.scandir', side_effect=PermissionError('Read denied')):
        result = CliRunner().invoke(app, ['-r', str(config), '-s', str(scan_tree)])

    assert result.exit_code == 2
    assert result.stdout == ''
    assert 'Cannot scan' in result.stderr


@pytest.fixture
def deletions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Audit real deletions and confine them to this test's temporary directory."""
    original_unlink = Path.unlink
    output = sys.stdout
    deleted: list[Path] = []

    def audited_unlink(path: Path, missing_ok: bool = False) -> None:
        target = path.resolve()

        if not target.is_relative_to(tmp_path.resolve()):
            raise AssertionError(f'Deletion outside the test directory: {target}')

        print(f'Test deletion target: {target}', file=output, flush=True)
        original_unlink(path, missing_ok=missing_ok)
        deleted.append(target)

    monkeypatch.setattr(Path, 'unlink', audited_unlink)
    return deleted


@pytest.mark.parametrize(
    ('rule', 'delete', 'code', 'remains'),
    [
        ({'sha1': SHA1}, True, 0, False),
        (3, True, 0, False),
        (4, True, 1, True),
        (None, False, 0, True),
    ],
)
def test_delete_predicate(
        tmp_path: Path,
        deletions: list[Path],
        rule: object,
        delete: bool,
        code: int,
        remains: bool,
    ) -> None:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: rule})
    arguments = ['-r', str(config), str(path)]

    if delete:
        arguments.append('--delete')

    result = CliRunner().invoke(app, arguments)
    assert result.exit_code == code
    assert path.exists() is remains
    assert result.stdout == (f'Deleting: {path}\n' if delete and code == 0 else '')
    assert result.stderr == ''
    assert len(deletions) == (0 if remains else 1)
    assert config.is_file()


def test_delete_pipeline(tmp_path: Path, deletions: list[Path]) -> None:
    selected = tmp_path / 'first file.txt'
    rejected = tmp_path / 'second.txt'
    last = tmp_path / 'third.txt'
    selected.write_bytes(b'abc')
    rejected.write_bytes(b'wrong')
    last.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {selected.name: {'sha1': SHA1}, rejected.name: 3, last.name: 3})
    result = CliRunner().invoke(app, ['-r', str(config), '--delete'], input=f'{selected}\n{rejected}\n{last}\n')
    assert result.exit_code == 0
    assert result.stdout == f'Deleting: {selected}\nDeleting: {last}\n'
    assert result.stderr == ''
    assert deletions == [selected, last]
    assert rejected.read_bytes() == b'wrong'
    assert config.is_file()


@pytest.mark.parametrize(
    ('options', 'deleted'),
    [
        ([], {'root.txt'}),
        (['-R'], {'root.txt', 'sub/child.txt', 'sub/deep/leaf.txt'}),
        (['--max-depth', '1'], {'root.txt', 'sub/child.txt'}),
    ],
)
def test_scan_delete(
        scan_tree: Path,
        tmp_path: Path,
        deletions: list[Path],
        options: list[str],
        deleted: set[str],
    ) -> None:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': {'size': 3}}, {'match_with': 'glob'})
    result = CliRunner().invoke(app, ['-r', str(config), '-s', '--delete', *options, str(scan_tree)])
    assert result.exit_code == 0
    assert set(result.stdout.splitlines()) == {f'Deleting: {name}' for name in deleted}
    assert result.stderr == ''
    assert {path.relative_to(scan_tree).as_posix() for path in deletions} == deleted
    assert (scan_tree / 'root.bin').read_bytes() == b'abc'
    assert (scan_tree / 'sub' / 'deep').is_dir()
    assert config.is_file()

    for name in ('root.txt', 'sub/child.txt', 'sub/deep/leaf.txt'):
        assert (scan_tree / name).exists() is (name not in deleted)


def test_delete_failure_is_reported(tmp_path: Path) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: 3})

    with patch.object(Path, 'unlink', autospec=True, side_effect=PermissionError('Delete denied')) as unlink:
        result = CliRunner().invoke(app, ['-r', str(config), '--delete', str(path)])
        unlink.assert_called_once_with(path)

    assert result.exit_code == 2
    assert result.stdout == f'Deleting: {path}\n'
    assert 'Cannot delete' in result.stderr
    assert path.read_bytes() == b'abc'


@pytest.mark.parametrize(
    'parameter', [False, {'unknown': None}, {'sha1': 'a' * 32}, {'md5': 'g' * 32}, [None, 'g' * 64]]
)
def test_delete_validates_all_configs_first(tmp_path: Path, parameter: object) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    first = tmp_path / 'first.json'
    second = tmp_path / 'second.json'
    _write_config(first, {path.name: None})
    _write_config(second, {path.name: parameter})

    with (
        patch('matchfile.cli.matches_file') as match_file,
        patch.object(Path, 'unlink', autospec=True) as unlink,
    ):
        result = CliRunner().invoke(app, ['-r', str(first), '-r', str(second), '--delete', str(path)])
        match_file.assert_not_called()
        unlink.assert_not_called()

    assert result.exit_code == 2
    assert result.stdout == ''
    assert path.read_bytes() == b'abc'


def test_delete_does_not_run_after_match_error(tmp_path: Path) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: None})

    with (
        patch('matchfile.cli.matches_file', side_effect=PermissionError('Read denied')),
        patch.object(Path, 'unlink', autospec=True) as unlink,
    ):
        result = CliRunner().invoke(app, ['-r', str(config), '--delete', str(path)])
        unlink.assert_not_called()

    assert result.exit_code == 2
    assert result.stdout == ''
    assert 'Cannot match' in result.stderr
    assert path.read_bytes() == b'abc'


@pytest.mark.parametrize('rule', [3, 4])
def test_exit_zero_predicate(tmp_path: Path, rule: object) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: rule})
    result = CliRunner().invoke(app, ['-r', str(config), '--exit-zero', str(path)])
    assert result.exit_code == 0
    assert result.stdout == ''
    assert result.stderr == ''
    assert path.read_bytes() == b'abc'


@pytest.mark.parametrize(('rule', 'selected'), [(3, True), (4, False)])
def test_exit_zero_pipeline(tmp_path: Path, rule: object, selected: bool) -> None:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: rule})
    result = CliRunner().invoke(app, ['-r', str(config), '--exit-zero'], input=f'{path}\n')
    assert result.exit_code == 0
    assert result.stdout == (f'{path}\n' if selected else '')
    assert result.stderr == ''


def test_exit_zero_empty_input(tmp_path: Path) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {})
    result = CliRunner().invoke(app, ['-r', str(config), '--exit-zero'], input='')
    assert result.exit_code == 0
    assert result.stdout == ''
    assert result.stderr == ''


@pytest.mark.parametrize('delete', [False, True])
def test_exit_zero_scan(scan_tree: Path, tmp_path: Path, deletions: list[Path], delete: bool) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': 4}, {'match_with': 'glob'})
    arguments = ['-r', str(config), '-s', '-R', '--exit-zero', str(scan_tree)]

    if delete:
        arguments.append('--delete')

    result = CliRunner().invoke(app, arguments)
    assert result.exit_code == 0
    assert result.stdout == ''
    assert result.stderr == ''
    assert deletions == []

    for name in ('root.txt', 'root.bin', 'sub/child.txt', 'sub/deep/leaf.txt'):
        assert (scan_tree / name).read_bytes() == b'abc'


@pytest.mark.parametrize(
    'content',
    [
        '{',
        '{"rules": {"sample.txt": {"unknown": null}}}',
        '{"config": {"ignorecase": "false"}, "rules": {}}',
    ],
)
def test_exit_zero_keeps_configuration_errors(tmp_path: Path, content: str) -> None:
    config = tmp_path / 'rules.json'
    config.write_text(content, encoding='utf-8')
    result = CliRunner().invoke(app, ['-r', str(config), '--exit-zero'], input='')
    assert result.exit_code == 2
    assert result.stdout == ''
    assert result.stderr


@pytest.mark.parametrize('options', [['--unknown'], ['--scan'], ['--recursive'], ['--max-depth', '-1']])
def test_exit_zero_keeps_argument_errors(tmp_path: Path, options: list[str]) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {})
    result = CliRunner().invoke(app, ['-r', str(config), '--exit-zero', *options], input='')
    assert result.exit_code == 2
    assert result.stdout == ''
    assert result.stderr


@pytest.mark.parametrize(
    ('option', 'patch_target'),
    [
        ('', 'matchfile.cli.matches_file'),
        ('--scan', 'matchfile.scanning.os.scandir'),
        ('--delete', 'pathlib.Path.unlink'),
    ],
)
def test_exit_zero_keeps_io_errors(tmp_path: Path, option: str, patch_target: str) -> None:
    root = tmp_path / 'scan'
    root.mkdir()
    path = root / 'sample.txt'
    path.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {path.name: None})
    arguments = ['-r', str(config), '--exit-zero']

    if option:
        arguments.append(option)

    arguments.append(str(root if option == '--scan' else path))

    with patch(patch_target, side_effect=PermissionError('Operation denied')) as operation:
        result = CliRunner().invoke(app, arguments)
        operation.assert_called_once()

    assert result.exit_code == 2
    assert result.stdout == (f'Deleting: {path}\n' if option == '--delete' else '')
    assert result.stderr
    assert path.read_bytes() == b'abc'


def test_delete_aborts_before_unlink_on_broken_pipe(tmp_path: Path) -> None:
    first = tmp_path / 'first.txt'
    second = tmp_path / 'second.txt'
    first.write_bytes(b'abc')
    second.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': 3}, {'match_with': 'glob'})
    real_echo = typer.echo

    def fail_stdout(message: object = None, *, err: bool = False) -> None:
        if not err:
            raise BrokenPipeError('Broken pipe')

        real_echo(message, err=True)

    with (
        patch('matchfile.cli.typer.echo', side_effect=fail_stdout),
        patch('matchfile.cli.matches_file', return_value=True) as match_file,
        patch.object(Path, 'unlink', autospec=True) as unlink,
    ):
        result = CliRunner().invoke(app, ['-r', str(config), '--delete'], input=f'{first}\n{second}\n')

    assert result.exit_code == 2
    assert match_file.call_count == 1
    unlink.assert_not_called()
    assert result.stdout == ''
    assert 'Cannot write output' in result.stderr
    assert 'Cannot delete' not in result.stderr
    assert first.read_bytes() == b'abc'
    assert second.read_bytes() == b'abc'


def test_output_broken_pipe_stops_later_files(scan_tree: Path, tmp_path: Path) -> None:
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': 3}, {'match_with': 'glob'})
    real_echo = typer.echo

    def fail_stdout(message: object = None, *, err: bool = False) -> None:
        if not err:
            raise BrokenPipeError('Broken pipe')

        real_echo(message, err=True)

    with (
        patch('matchfile.cli.typer.echo', side_effect=fail_stdout),
        patch('matchfile.cli.matches_file', return_value=True) as match_file,
    ):
        result = CliRunner().invoke(app, ['-r', str(config), '-s', '-R', str(scan_tree)])

    assert result.exit_code == 2
    assert match_file.call_count == 1
    assert result.stdout == ''
    assert 'Cannot write output' in result.stderr
    assert 'Cannot match' not in result.stderr


def test_non_terminal_cli_skips_matching_progress(tmp_path: Path) -> None:
    first = tmp_path / 'first.txt'
    second = tmp_path / 'second.txt'
    first.write_bytes(b'abc')
    second.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': {'sha1': SHA1}}, {'match_with': 'glob'})

    with (
        patch('matchfile.matching.Console') as create_console,
        patch('matchfile.matching.Progress') as create_progress,
    ):
        result = CliRunner().invoke(app, ['-r', str(config), '-s', str(tmp_path)])

    assert result.exit_code == 0
    assert set(result.stdout.splitlines()) == {'first.txt', 'second.txt'}
    assert result.stderr == ''
    create_console.assert_not_called()
    create_progress.assert_not_called()


@pytest.mark.parametrize('exit_zero', [False, True])
def test_stdin_read_error_after_match_reports_stdin(tmp_path: Path, exit_zero: bool) -> None:
    first = tmp_path / 'first.txt'
    first.write_bytes(b'abc')
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': {'size': 3}}, {'match_with': 'glob'})
    arguments = ['-r', str(config)]

    if exit_zero:
        arguments.append('--exit-zero')

    class _FailingStdin:
        def isatty(self) -> bool:
            return False

        def __iter__(self) -> Iterator[str]:
            yield f'{first}\n'
            raise OSError('Input interrupted')

    with patch('matchfile.cli.sys', new=SimpleNamespace(stdin=_FailingStdin())):
        result = CliRunner().invoke(app, arguments)

    assert result.exit_code == 2
    assert result.stdout == f'{first}\n'
    assert result.stderr == 'Cannot read stdin: Input interrupted\n'
    assert str(first) not in result.stderr
    assert 'Cannot match' not in result.stderr


@pytest.mark.parametrize('include_filename', [False, True])
def test_scan_subdirectory_error_reports_failing_directory(
        scan_tree: Path,
        tmp_path: Path,
        include_filename: bool,
    ) -> None:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    config = tmp_path / 'rules.json'
    _write_config(config, {'*.txt': {'size': 3}}, {'match_with': 'glob'})
    failing_dir = scan_tree / 'sub'
    real_scandir = os.scandir

    def failing_scandir(target: Path) -> object:
        if target == failing_dir:
            if include_filename:
                raise PermissionError(errno.EACCES, 'Read denied', str(failing_dir))

            raise PermissionError('Read denied')

        return real_scandir(target)

    with patch('matchfile.scanning.os.scandir', side_effect=failing_scandir):
        result = CliRunner().invoke(app, ['-r', str(config), '-s', '-R', str(scan_tree)])

    assert result.exit_code == 2
    assert result.stdout == 'root.txt\n'
    assert f'Cannot scan {failing_dir}:' in result.stderr
