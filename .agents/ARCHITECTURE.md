# Architecture

## Entry Points & Packaging

- **CLI entry point**: `matchfile.cli:app` (`[project.scripts]` in [pyproject.toml](file:///p:/repos/matchfile/pyproject.toml)), built with Typer and Rich on Python 3.15+.
- **Packaging & versioning**: Built with Hatchling and `uv-dynamic-versioning`. Package versions are derived from Git history and version tags (e.g. `v1.0.0`); retain the dynamic version configuration in [pyproject.toml](file:///p:/repos/matchfile/pyproject.toml).

## Codebase Map

| Module | Responsibility |
| --- | --- |
| [src/matchfile/cli.py](file:///p:/repos/matchfile/src/matchfile/cli.py) | Typer CLI (`main`), flag validation, eager rule loading (`_load_rules`), candidate streaming (`_input_files`), `--delete` / `--abspath` output handling, and exit code / error reporting. |
| [src/matchfile/config.py](file:///p:/repos/matchfile/src/matchfile/config.py) | JSON config/rules document validation (`parse_match_options`, `parse_config`), `TypedDict` schemas (`MatchOptionsData`, `RuleConfigData`), and eager `KeyMatcher` + `Rule` construction (`RuleConfig`, `RuleEntry`). |
| [src/matchfile/key_matching.py](file:///p:/repos/matchfile/src/matchfile/key_matching.py) | Path-part extraction (`match_text` for `MatchPart`: `name`, `path`, `stem`, `ext`) and key pattern compilation (`KeyMatcher` for `MatchWith`: `equal`, `regex`, `glob`, `wildcard`) with `ignorecase`. |
| [src/matchfile/rules.py](file:///p:/repos/matchfile/src/matchfile/rules.py) | Immutable rule AST (`BoolRule`, `SizeRule`, `HashRule`, `AnyRule`, `AllRule`) and JSON parameter parser (`create_rule`). |
| [src/matchfile/matching.py](file:///p:/repos/matchfile/src/matchfile/matching.py) | File evaluation (`matches_file`, `matches_rule`), metadata-only rule simplification (`_simplify_rule`), upfront hash algorithm collection (`_collect_hashes`), shared single-pass streaming hash computation (`_FileState`), and Rich `stderr` progress bar. |
| [src/matchfile/scanning.py](file:///p:/repos/matchfile/src/matchfile/scanning.py) | Lazy iterative directory traversal (`scan_files`) with explicit `max_depth` control and symlink/junction cycle prevention. |
| [tests/](file:///p:/repos/matchfile/tests/test_cli.py) | Unit and CLI suites (`test_cli.py`, `test_config.py`, `test_key_matching.py`, `test_matching.py`, `test_rules.py`, `test_scanning.py`). |

## Execution Flow

1. **CLI validation** ([cli.py](file:///p:/repos/matchfile/src/matchfile/cli.py)): Reject invalid flag combinations (`--recursive` / `--max-depth` without `--scan`, directory `PATH` without `--scan`, non-directory `PATH` with `--scan`, omitted `PATH` when `sys.stdin.isatty()`) before reading rule files or targets.
2. **Eager config load & compile** (`_load_rules` -> `parse_config`): Read and parse all `--rule` / `-r` JSON files, validate options and rule schemas, and compile all `KeyMatcher` regexes before touching any target file or running any deletion.
3. **Lazy candidate iteration** (`_input_files`): Yield `(candidate, output)` pairs from `scan_files` (with relative POSIX output), single `PATH` (`output=None`), or `sys.stdin` (stripping trailing `\n` then `\r`, skipping empty lines).
4. **Evaluation & action** (`matches_file`): Check `path.is_file()`, extract `match_text` per config, collect all matching entries across configs into a single `AnyRule`, and evaluate via `matches_rule` (short-circuiting size checks, streaming shared hashes once). On match, format `--abspath` if requested, and emit output via `_write_output` (which flushes `stdout` and aborts immediately with exit `2` on write errors). Under `--delete`, `Deleting: <path>` is written and flushed before `candidate.unlink()` so no file is deleted without recording the operation.
5. **Exit status**: Exit `2` if any configuration, traversal, `stdout` write, match, or deletion error occurred; otherwise `0` if any file matched or `--exit-zero` is set, else `1`.

## Architectural Boundaries & Invariants

- **Parse vs. evaluation separation**: [config.py](file:///p:/repos/matchfile/src/matchfile/config.py), [key_matching.py](file:///p:/repos/matchfile/src/matchfile/key_matching.py), and [rules.py](file:///p:/repos/matchfile/src/matchfile/rules.py) never access the filesystem (`Path.stat`, `open`, etc.). [matching.py](file:///p:/repos/matchfile/src/matchfile/matching.py) only evaluates parsed `Rule` objects and never interprets raw JSON values.
- **Symlink & path normalization**:
  - `match_text(..., MatchPart.PATH)` and `--abspath` use `Path.absolute()`, never `Path.resolve()`, so symlink spellings are preserved.
  - `MatchPart.PATH` normalizes to `/` via `.as_posix()` so path rules remain cross-platform; `--abspath` converts emitted paths using `str(candidate.absolute())` (native separators).
  - `scan_files` calls `entry.is_file()` (default `follow_symlinks=True`), so symlinks pointing to files are yielded as candidates and `--delete` unlinks the symlink itself without modifying its target. Directory descent checks `entry.is_dir(follow_symlinks=False)` and `not candidate.is_junction()` to avoid cycles across POSIX symlinks and Windows junctions.
- **Object rule evaluation order**: `create_rule` places `SizeRule` before hash conditions in object AND rules so size mismatches never require content reads, regardless of JSON field order. Hash conditions retain their relative order; array OR rules retain their input order.
- **Single-pass shared streaming hashes**: `matches_file` gathers all matched `RuleEntry.rule` nodes across all `--rule` configs into one `AnyRule` before calling `matches_rule`. `matches_rule` first simplifies `BoolRule` and `SizeRule` (using a lazily cached `stat().st_size` on `_FileState`) via `_simplify_rule`, discarding size-eliminated branches before `_collect_hashes` runs and returning early without opening the file if the rule resolves to `BoolRule`. For any remaining hash-dependent branches, `_collect_hashes` discovers only reachable `HashRule` algorithms and `_FileState.matches_hash` computes those digests together in one streaming read (`HASH_CHUNK_SIZE`, 2 MiB).
- **Progress output safety**: `cli.main` checks `Console(stderr=True).is_terminal` once before processing files, and `_FileState.matches_hash` constructs `Console(stderr=True)` only when `show_progress` is `True` and constructs Rich `Progress(..., transient=True)` (plus `os.fstat`) only when `console.is_terminal` is `True`, falling back to a plain streaming loop otherwise so `stdout` stays clean and non-TTY/small-file runs avoid per-file Rich overhead.
- **Error contract**:
  - Configuration and parse errors raise `ValueError` or `TypeError` in `config.py`/`rules.py`/`key_matching.py`, which `_load_rules` converts into `typer.BadParameter` (exit code `2`) before any matching or deletion begins.
  - Per-file `OSError` during `matches_file` or `candidate.unlink()` prints `Cannot {operation} {candidate}: {exc}` to `stderr`, sets `had_errors = True`, and continues processing later files; the final exit code is `2` even if other files matched or `--exit-zero` is set.
  - `stdout` write errors (including `BrokenPipeError`) in `_write_output` abort immediately with `Cannot write output: {exc}` on `stderr` and exit code `2` before any `candidate.unlink()` runs or later files are processed.
  - Outer `OSError` during directory enumeration (`os.scandir`) aborts immediately with `Cannot scan {path}: {exc}` on `stderr` and exit code `2`.

## Design Rationale & Legacy Compatibility

- **Structured rule schema**: Rule files require `{"rules": {...}}` with optional `"config"`. An earlier flat `{filename: rule}` JSON schema was intentionally retired and is rejected by `parse_config`.
- **Boolean rule rejection**: Both standalone shorthand rules in `rules.create_rule` and named `{"size": ...}` rules in `_create_named_rule` explicitly reject Python `bool` (`isinstance(value, bool)`) as configuration errors (`ValueError`), rather than coercing JSON booleans to `SizeRule(1)` / `SizeRule(0)`. Legacy `cleanup-ads.py` bool-as-size compatibility was intentionally removed.
- **Strict hash configuration validation**: Bare string shorthand rules infer `md5`/`sha1`/`sha256` from lengths `32`, `40`, or `64`. Both shorthand and named object rules pass through `_create_hash_rule`, requiring the algorithm's exact hexadecimal length and only ASCII `0-9`, `a-f`, or `A-F`. Invalid hashes raise `ValueError` during eager configuration loading, including within nested arrays, so they cannot silently become nonmatching rules or allow matching/deletion to start. Accepted digest spelling is preserved; evaluation compares case-insensitively (`expected.lower()`).
- **Platform-independent key matching**: `KeyMatcher` compiles `glob` via `glob.translate(..., recursive=True, include_hidden=True, seps='/')`, `wildcard` via `fnmatch.translate`, `regex` directly, and uses `str.casefold()` for case-insensitive `equal`. Case sensitivity is governed solely by `config.ignorecase` regardless of OS filesystem case rules.
- **Test deletion safety**: [tests/test_cli.py](file:///p:/repos/matchfile/tests/test_cli.py) uses the `deletions` fixture to wrap `Path.unlink` and assert every deleted resolved path resides under `tmp_path`, preventing accidental deletions outside test directories.
