"""Evaluate parsed rules against files using shared streaming hash results."""

import hashlib
import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from rich.console import Console
from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn

from .config import RuleConfig
from .key_matching import match_text
from .rules import AllRule, AnyRule, BoolRule, HashRule, Rule, SizeRule

HASH_CHUNK_SIZE = 2 * 1024 * 1024


def _collect_hashes(rule: Rule) -> set[str]:
    if isinstance(rule, HashRule):
        return {rule.name}

    names: set[str] = set()

    if isinstance(rule, (AnyRule, AllRule)):
        for child in rule.rules:
            names.update(_collect_hashes(child))

    return names


@dataclass
class _FileState:
    path: Path
    show_progress: bool
    algorithms: set[str] = field(default_factory=set)
    size: int | None = field(default=None, init=False)
    digests: dict[str, str] | None = field(default=None, init=False)

    def file_size(self) -> int:
        if self.size is None:
            self.size = self.path.stat().st_size

        return self.size

    def matches_hash(self, name: str, expected: str) -> bool:
        if self.digests is None:
            hashers = {algorithm: hashlib.new(algorithm) for algorithm in self.algorithms}

            with self.path.open('rb') as stream:
                console = Console(stderr=True) if self.show_progress else None

                if console is not None and console.is_terminal:
                    with Progress(
                        TextColumn('{task.description}', markup=False),
                        BarColumn(),
                        DownloadColumn(),
                        TransferSpeedColumn(),
                        TimeRemainingColumn(),
                        console=console,
                        transient=True,
                    ) as progress:
                        task = progress.add_task(f'Hashing {self.path.name}', total=os.fstat(stream.fileno()).st_size)

                        while chunk := stream.read(HASH_CHUNK_SIZE):
                            for hasher in hashers.values():
                                hasher.update(chunk)

                            progress.update(task, advance=len(chunk))
                else:
                    while chunk := stream.read(HASH_CHUNK_SIZE):
                        for hasher in hashers.values():
                            hasher.update(chunk)

            self.digests = {algorithm: hasher.hexdigest() for algorithm, hasher in hashers.items()}

        return self.digests[name] == expected.lower()


def _simplify_rule(state: _FileState, rule: Rule) -> Rule:
    match rule:
        case BoolRule() | HashRule():
            return rule
        case SizeRule(size):
            return BoolRule(state.file_size() == size)
        case AnyRule(children):
            pending: list[Rule] = []

            for child in children:
                simplified = _simplify_rule(state, child)

                if isinstance(simplified, BoolRule):
                    if simplified.value:
                        return simplified

                    continue

                pending.append(simplified)

            if not pending:
                return BoolRule(False)

            return pending[0] if len(pending) == 1 else AnyRule(tuple(pending))
        case AllRule(children):
            pending = []

            for child in children:
                simplified = _simplify_rule(state, child)

                if isinstance(simplified, BoolRule):
                    if not simplified.value:
                        return simplified

                    continue

                pending.append(simplified)

            if not pending:
                return BoolRule(True)

            return pending[0] if len(pending) == 1 else AllRule(tuple(pending))

    raise TypeError(f'Expected a parsed Rule, got {type(rule).__name__}.')


def _matches_rule(state: _FileState, rule: Rule) -> bool:
    match rule:
        case BoolRule(value):
            return value
        case SizeRule(size):
            return state.file_size() == size
        case HashRule(name, digest):
            return state.matches_hash(name, digest)
        case AnyRule(children):
            return any(_matches_rule(state, child) for child in children)
        case AllRule(children):
            return all(_matches_rule(state, child) for child in children)

    raise TypeError(f'Expected a parsed Rule, got {type(rule).__name__}.')


def matches_rule(path: Path, rule: Rule, *, show_progress: bool = False) -> bool:
    """Match an already parsed rule; never interpret JSON parameters."""

    state = _FileState(path, show_progress)
    simplified = _simplify_rule(state, rule)

    if isinstance(simplified, BoolRule):
        return simplified.value

    state.algorithms = _collect_hashes(simplified)
    return _matches_rule(state, simplified)


def matches_file(
        path: Path,
        configs: Iterable[RuleConfig],
        *,
        show_progress: bool = False,
    ) -> bool:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    """Select parsed rules by configured key matching and combine them with OR."""

    if not path.is_file():
        return False

    rules: list[Rule] = []

    for config in configs:
        value = match_text(path, config.options.match_part)
        rules.extend(entry.rule for entry in config.entries if entry.matcher.matches(value))

    # Collect across all matching keys before evaluating so OR branches share digests.
    return matches_rule(path, AnyRule(tuple(rules)), show_progress=show_progress)
