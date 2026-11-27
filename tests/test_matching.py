"""Verify parsed rules against files independently of parameter parsing."""

import hashlib
import io
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import patch

import pytest
from rich.console import Console

from matchfile.config import RuleConfig, RuleEntry
from matchfile.key_matching import KeyMatcher, MatchOptions, MatchPart, MatchWith
from matchfile.matching import HASH_CHUNK_SIZE, matches_file, matches_rule
from matchfile.rules import AllRule, AnyRule, BoolRule, HashRule, Rule, SizeRule, create_rule

MD5 = '900150983cd24fb0d6963f7d28e17f72'
SHA1 = 'a9993e364706816aba3e25717850c26c9cd0d89d'
SHA256 = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'


def _config(rules: Mapping[str, Rule], options: MatchOptions | None = None) -> RuleConfig:
    if options is None:
        options = MatchOptions()

    entries = tuple(
        RuleEntry(KeyMatcher(pattern, options.match_with, options.ignorecase), rule) for pattern, rule in rules.items()
    )
    return RuleConfig(options, entries)


@pytest.fixture
def sample_file(tmp_path: Path) -> Path:
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'abc')
    return path


@pytest.mark.parametrize(
    ('rule', 'expected'),
    [
        (BoolRule(True), True),
        (BoolRule(False), False),
        (SizeRule(3), True),
        (SizeRule(4), False),
        (SizeRule(-1), False),
        (HashRule('md5', MD5), True),
        (HashRule('sha1', SHA1.upper()), True),
        (HashRule('sha256', SHA256), True),
        (HashRule('md5', '0' * 32), False),
        (HashRule('sha1', '0' * 40), False),
        (HashRule('sha256', '0' * 64), False),
        (HashRule('sha1', MD5), False),
        (HashRule('md5', SHA1), False),
        (AnyRule(()), False),
        (AllRule(()), True),
        (AnyRule((SizeRule(4), HashRule('md5', MD5))), True),
        (AnyRule((SizeRule(4), BoolRule(False))), False),
        (AllRule((SizeRule(3), HashRule('sha1', SHA1))), True),
        (AllRule((SizeRule(4), HashRule('sha1', SHA1))), False),
        (AllRule((HashRule('sha1', SHA1), SizeRule(4))), False),
        (AnyRule((AllRule((SizeRule(4),)), AllRule((SizeRule(3), HashRule('sha1', SHA1))))), True),
    ],
)
def test_match_rule(sample_file: Path, rule: Rule, expected: bool) -> None:
    assert matches_rule(sample_file, rule) is expected


def test_filename_selection_and_config_or(sample_file: Path) -> None:
    assert matches_file(sample_file, [_config({'other.txt': BoolRule(True)}), _config({sample_file.name: SizeRule(3)})])
    assert not matches_file(sample_file, [_config({'other.txt': BoolRule(True)})])
    assert not matches_file(sample_file, [_config({sample_file.name.upper(): BoolRule(True)})])
    assert not matches_file(
        sample_file, [_config({sample_file.name: SizeRule(4)}), _config({sample_file.name: SizeRule(5)})]
    )
    assert not matches_file(sample_file, [])
    assert not matches_file(sample_file.parent, [_config({sample_file.parent.name: BoolRule(True)})])
    assert not matches_file(sample_file.with_name('missing.txt'), [_config({'missing.txt': BoolRule(True)})])


def test_combined_hashes_read_once(tmp_path: Path) -> None:
    data = b'a' * HASH_CHUNK_SIZE + b'bc'
    path = tmp_path / 'large.bin'
    path.write_bytes(data)
    rule = AllRule(tuple(HashRule(name, hashlib.new(name, data).hexdigest()) for name in ('md5', 'sha1', 'sha256')))

    with patch.object(Path, 'open', autospec=True, side_effect=Path.open) as open_file:
        assert matches_rule(path, rule)
        open_file.assert_called_once_with(path, 'rb')


def test_hashes_shared_across_or_configs(sample_file: Path) -> None:
    configs = [
        _config({sample_file.name: HashRule('md5', '0' * 32)}),
        _config({sample_file.name: HashRule('sha1', '0' * 40)}),
        _config({sample_file.name: HashRule('sha256', SHA256)}),
    ]

    with patch.object(Path, 'open', autospec=True, side_effect=Path.open) as open_file:
        assert matches_file(sample_file, configs)
        open_file.assert_called_once_with(sample_file, 'rb')


@pytest.mark.parametrize(
    'parameter',
    [
        {'size': 4, 'sha1': SHA1, 'md5': MD5},
        {'sha1': SHA1, 'size': 4, 'md5': MD5},
        {'sha1': SHA1, 'md5': MD5, 'size': 4},
    ],
)
def test_size_mismatch_avoids_hash_read(sample_file: Path, parameter: dict[str, object]) -> None:
    rule = create_rule(parameter)

    with patch.object(Path, 'open') as open_file:
        assert not matches_rule(sample_file, rule)
        open_file.assert_not_called()


def test_hash_progress_uses_stderr(sample_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    output = io.StringIO()
    # The test runner may disable interactive rendering independently of TTY detection.
    monkeypatch.setenv('TERM', 'xterm')
    console = Console(file=output, force_terminal=True, force_interactive=True, width=100)

    with patch('matchfile.matching.Console', return_value=console) as create_console:
        assert matches_rule(sample_file, HashRule('sha1', SHA1), show_progress=True)
        create_console.assert_called_once_with(stderr=True)

    assert 'Hashing sample.txt' in output.getvalue()


def test_size_rule_has_no_hash_progress(sample_file: Path) -> None:
    with patch('matchfile.matching.Console') as create_console:
        assert matches_rule(sample_file, SizeRule(3), show_progress=True)
        create_console.assert_not_called()


def test_hash_progress_disabled_skips_console_and_progress(sample_file: Path) -> None:
    with (
        patch('matchfile.matching.Console') as create_console,
        patch('matchfile.matching.Progress') as create_progress,
        patch('matchfile.matching.os.fstat') as fstat,
    ):
        assert matches_rule(sample_file, HashRule('sha1', SHA1))
        create_console.assert_not_called()
        create_progress.assert_not_called()
        fstat.assert_not_called()


def test_non_terminal_stderr_skips_progress(sample_file: Path) -> None:
    console = Console(file=io.StringIO(), force_terminal=False)

    with (
        patch('matchfile.matching.Console', return_value=console) as create_console,
        patch('matchfile.matching.Progress') as create_progress,
        patch('matchfile.matching.os.fstat') as fstat,
    ):
        assert matches_rule(sample_file, HashRule('sha1', SHA1), show_progress=True)
        create_console.assert_called_once_with(stderr=True)
        create_progress.assert_not_called()
        fstat.assert_not_called()


def test_overlapping_keys_share_hashes(sample_file: Path) -> None:
    config = _config(
        {
            '*.txt': HashRule('md5', '0' * 32),
            'sample.*': HashRule('sha1', '0' * 40),
            '*.t?t': HashRule('sha256', SHA256),
        },
        MatchOptions(match_with=MatchWith.GLOB),
    )

    with patch.object(Path, 'open', autospec=True, side_effect=Path.open) as open_file:
        assert matches_file(sample_file, [config])
        open_file.assert_called_once_with(sample_file, 'rb')


@pytest.mark.parametrize(
    ('part', 'pattern'),
    [(MatchPart.NAME, 'sample.txt'), (MatchPart.STEM, 'sample'), (MatchPart.EXT, '.txt')],
)
def test_config_selects_path_part(sample_file: Path, part: MatchPart, pattern: str) -> None:
    config = _config({pattern: SizeRule(3)}, MatchOptions(match_part=part))
    assert matches_file(sample_file, [config])


def test_path_matching_uses_absolute_path(sample_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(sample_file.parent)
    config = _config({sample_file.as_posix(): SizeRule(3)}, MatchOptions(match_part=MatchPart.PATH))
    assert matches_file(Path(sample_file.name), [config])


def test_unmatched_keys_do_not_read_contents(sample_file: Path) -> None:
    configs = [
        _config({'*.bin': HashRule('sha1', SHA1)}, MatchOptions(match_with=MatchWith.GLOB)),
        _config({'.txt': SizeRule(3)}, MatchOptions(match_part=MatchPart.EXT)),
    ]

    with patch.object(Path, 'open') as open_file:
        assert matches_file(sample_file, configs)
        open_file.assert_not_called()


def test_pruned_size_branches_skip_unused_hash_algorithms(sample_file: Path) -> None:
    rule = AnyRule(
        (
            AllRule((SizeRule(4), HashRule('md5', MD5))),
            AllRule((SizeRule(3), HashRule('sha256', SHA256))),
            AllRule((SizeRule(5), HashRule('sha1', SHA1))),
        )
    )

    with patch('matchfile.matching.hashlib.new', wraps=hashlib.new) as create_hasher:
        assert matches_rule(sample_file, rule)
        assert [call.args[0] for call in create_hasher.call_args_list] == ['sha256']

    configs = [
        _config({sample_file.name: AllRule((SizeRule(4), HashRule('md5', MD5)))}),
        _config({sample_file.name: AllRule((SizeRule(3), HashRule('sha256', SHA256)))}),
    ]

    with patch('matchfile.matching.hashlib.new', wraps=hashlib.new) as create_hasher:
        assert matches_file(sample_file, configs)
        assert [call.args[0] for call in create_hasher.call_args_list] == ['sha256']


@pytest.mark.parametrize(
    'rule',
    [
        AnyRule((HashRule('sha256', '0' * 64), SizeRule(3))),
        AnyRule((HashRule('sha256', '0' * 64), BoolRule(True))),
        AnyRule((AllRule((SizeRule(3), HashRule('sha256', '0' * 64))), AllRule(()))),
    ],
)
def test_satisfied_non_hash_branch_avoids_hash_read(sample_file: Path, rule: Rule) -> None:
    with patch.object(Path, 'open') as open_file:
        assert matches_rule(sample_file, rule)
        open_file.assert_not_called()


def test_later_matching_config_avoids_earlier_hash_read(sample_file: Path) -> None:
    configs = [
        _config({sample_file.name: HashRule('sha256', '0' * 64)}),
        _config({sample_file.name: SizeRule(3)}),
    ]

    with patch.object(Path, 'open') as open_file:
        assert matches_file(sample_file, configs)
        open_file.assert_not_called()


def test_unsorted_all_rule_size_mismatch_avoids_hash_read(sample_file: Path) -> None:
    rule = AllRule((HashRule('sha1', SHA1), SizeRule(4)))

    with patch.object(Path, 'open') as open_file:
        assert not matches_rule(sample_file, rule)
        open_file.assert_not_called()


def test_multiple_size_rules_stat_once(sample_file: Path) -> None:
    rule = AnyRule((SizeRule(1), SizeRule(2), SizeRule(3)))

    with patch.object(Path, 'stat', autospec=True, side_effect=Path.stat) as stat_file:
        assert matches_rule(sample_file, rule)
        stat_file.assert_called_once_with(sample_file)
