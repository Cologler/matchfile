"""Parse JSON parameters into immutable, explicitly typed rules."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from string import hexdigits


@dataclass(frozen=True)
class BoolRule:
    value: bool


@dataclass(frozen=True)
class SizeRule:
    size: int


@dataclass(frozen=True)
class HashRule:
    name: str
    digest: str


@dataclass(frozen=True)
class AnyRule:
    rules: tuple[Rule, ...]


@dataclass(frozen=True)
class AllRule:
    rules: tuple[Rule, ...]


type Rule = BoolRule | SizeRule | HashRule | AnyRule | AllRule


def _legacy_hash_name(value: str) -> str:
    match len(value):
        case 32:
            return 'md5'
        case 40:
            return 'sha1'
        case 64:
            return 'sha256'

    raise ValueError(f'Unsupported bare hash length: {len(value)}. Expected 32, 40, or 64 characters.')


def _create_hash_rule(name: str, value: str) -> HashRule:
    expected_length = hashlib.new(name).digest_size * 2

    if len(value) != expected_length or any(character not in hexdigits for character in value):
        raise ValueError(f"Rule '{name}' expects exactly {expected_length} hexadecimal characters (0-9, a-f, A-F).")

    return HashRule(name, value)


def _create_named_rule(name: str, value: object) -> Rule:
    if name == 'size':
        # JSON booleans are distinct from integer parameters in named rules.
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"Rule 'size' expects an integer, got {type(value).__name__}.")

        return SizeRule(value)

    if name in ('md5', 'sha1', 'sha256'):
        if not isinstance(value, str):
            raise ValueError(f"Rule '{name}' expects a string, got {type(value).__name__}.")

        return _create_hash_rule(name, value)

    raise ValueError(f'Unknown rule name: {name!r}.')


def create_rule(value: object) -> Rule:
    """Parse one rule parameter without accessing the filesystem."""

    if value is None:
        return BoolRule(True)

    # Preserve cleanup-ads.py's bool-as-int behavior for existing rule files.
    if isinstance(value, int):
        return SizeRule(int(value))

    if isinstance(value, str):
        name = _legacy_hash_name(value)
        return _create_hash_rule(name, value)

    if isinstance(value, list):
        return AnyRule(tuple(create_rule(item) for item in value))

    if isinstance(value, dict):
        rules = [_create_named_rule(name, parameter) for name, parameter in value.items()]
        # Reject size mismatches before reading content, regardless of JSON field order.
        rules.sort(key=lambda rule: not isinstance(rule, SizeRule))
        return AllRule(tuple(rules))

    raise ValueError(f'Unsupported rule parameter type: {type(value).__name__}.')
