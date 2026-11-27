"""Command-line entry point for matchfile."""

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from .config import RuleConfig, parse_config
from .matching import matches_file
from .scanning import scan_files

app = typer.Typer()


def _load_rules(path: Path) -> RuleConfig:
    try:
        config: object = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise typer.BadParameter(f'Cannot read {path}: {exc}', param_hint='--rule / -r') from exc

    try:
        return parse_config(config)
    except (ValueError, TypeError) as exc:
        raise typer.BadParameter(f'{path}: {exc}', param_hint='--rule / -r') from exc


def _input_files(path: Path | None, scan: bool, max_depth: int | None) -> Iterator[tuple[Path, str | None]]:
    if scan:
        assert path is not None
        active_directory = path

        def _track_directory(directory: Path) -> None:
            nonlocal active_directory
            active_directory = directory

        try:
            for candidate in scan_files(path, max_depth, on_directory=_track_directory):
                yield candidate, candidate.relative_to(path).as_posix()
        except OSError as exc:
            target = exc.filename or active_directory
            typer.echo(f'Cannot scan {target}: {exc}', err=True)
            raise typer.Exit(code=2) from exc

        return

    if path is not None:
        yield path, None
        return

    try:
        for value in sys.stdin:
            candidate = value.removesuffix('\n').removesuffix('\r')

            if candidate:
                yield Path(candidate), candidate
    except OSError as exc:
        typer.echo(f'Cannot read stdin: {exc}', err=True)
        raise typer.Exit(code=2) from exc


def _write_output(message: str) -> None:
    try:
        typer.echo(message)
    except OSError as exc:
        try:
            typer.echo(f'Cannot write output: {exc}', err=True)
        except OSError:
            pass

        raise typer.Exit(code=2) from exc


@app.command(epilog='Exit codes: 0 matched (or no match with --exit-zero), 1 no match, 2 error.')
def main(
        rules: Annotated[
            list[Path],
            typer.Option(
                '--rule',
                '-r',
                exists=True,
                dir_okay=False,
                readable=True,
                help='JSON rule file; repeat to combine multiple files with OR.',
            ),
        ],
        path: Annotated[
            Path | None,
            typer.Argument(
                exists=True,
                readable=True,
                metavar='PATH',
                help='File to test, or directory with --scan; omit to read newline-delimited paths from stdin.',
            ),
        ] = None,
        scan: Annotated[
            bool,
            typer.Option('--scan', '-s', help='Scan directory PATH and print matching paths relative to it.'),
        ] = False,
        recursive: Annotated[
            bool,
            typer.Option(
                '--recursive',
                '-R',
                help='Scan all subdirectory levels (skips directory symlinks/junctions); requires --scan.',
            ),
        ] = False,
        max_depth: Annotated[
            int | None,
            typer.Option(
                '--max-depth',
                min=0,
                help=(
                    'Scan at most N subdirectory levels (overrides --recursive); '
                    'requires --scan. Zero scans PATH only.'
                ),
            ),
        ] = None,
        delete: Annotated[
            bool,
            typer.Option(
                '--delete',
                help='Delete matching files after verification and print "Deleting: <path>" before unlinking.',
            ),
        ] = False,
        exit_zero: Annotated[
            bool,
            typer.Option('--exit-zero', help='Return 0 when no files match; errors still return 2.'),
        ] = False,
        abspath: Annotated[
            bool,
            typer.Option(
                '--abspath',
                help='Print output paths as absolute paths with native separators (without resolving symlinks).',
            ),
        ] = False,
    ) -> None:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    """Match files against JSON rules in single-file, stdin pipeline, or directory scan mode."""

    if not scan and (recursive or max_depth is not None):
        raise typer.BadParameter('--recursive and --max-depth require --scan.', param_hint='--recursive / --max-depth')

    if scan:
        if path is None or not path.is_dir():
            raise typer.BadParameter('Provide a directory PATH when using --scan.', param_hint='PATH')
    elif path is not None and path.is_dir():
        raise typer.BadParameter('PATH must be a file unless --scan is set.', param_hint='PATH')

    if path is None and sys.stdin.isatty():
        raise typer.BadParameter('Provide PATH or pipe newline-delimited paths.', param_hint='PATH')

    configs = [_load_rules(rule_path) for rule_path in rules]
    depth_limit = max_depth if max_depth is not None else (None if recursive else 0)
    show_progress = Console(stderr=True).is_terminal
    matched = False
    had_errors = False

    for candidate, output in _input_files(path, scan, depth_limit):
        try:
            is_match = matches_file(candidate, configs, show_progress=show_progress)
        except OSError as exc:
            typer.echo(f'Cannot match {candidate}: {exc}', err=True)
            had_errors = True
            continue

        if not is_match:
            continue

        if abspath and (delete or output is not None):
            try:
                output = str(candidate.absolute())
            except OSError as exc:
                typer.echo(f'Cannot match {candidate}: {exc}', err=True)
                had_errors = True
                continue

        if delete:
            _write_output(f'Deleting: {output if output is not None else candidate}')

            try:
                candidate.unlink()
            except OSError as exc:
                typer.echo(f'Cannot delete {candidate}: {exc}', err=True)
                had_errors = True
                continue
        elif output is not None:
            _write_output(output)

        matched = True

    if had_errors:
        raise typer.Exit(code=2)

    raise typer.Exit(code=0 if exit_zero or matched else 1)
