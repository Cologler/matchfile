"""Command-line entry point for matchfile."""

import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from .matching import matches_file
from .rules import Rule, create_rule

app = typer.Typer()


def _load_rules(path: Path) -> dict[str, Rule]:
    try:
        config: object = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise typer.BadParameter(f'Cannot read {path}: {exc}', param_hint='--rule / -r') from exc

    if not isinstance(config, dict):
        raise typer.BadParameter(f'{path}: expected a JSON object keyed by filename.', param_hint='--rule / -r')

    try:
        return {name: create_rule(parameter) for name, parameter in config.items()}
    except ValueError as exc:
        raise typer.BadParameter(f'{path}: {exc}', param_hint='--rule / -r') from exc


@app.command()
def main(
        rules: Annotated[
            list[Path],
            typer.Option('--rule', '-r', exists=True, dir_okay=False, readable=True, help='JSON rule file; repeat for OR.'),
        ],
        path: Annotated[
            Path | None,
            typer.Argument(exists=True, dir_okay=False, readable=True, metavar='FILE'),
        ] = None,
    ) -> None:  # fmt: skip  # Preserve the project's multiline parameter indentation.
    """Test FILE quietly, or filter newline-delimited paths from standard input."""
    configs = [_load_rules(rule_path) for rule_path in rules]

    if path is None and sys.stdin.isatty():
        raise typer.BadParameter('Provide FILE or pipe newline-delimited paths.', param_hint='FILE')

    inputs = [str(path)] if path is not None else sys.stdin
    matched = False

    for value in inputs:
        candidate = value if path is not None else value.removesuffix('\n').removesuffix('\r')

        if not candidate:
            continue

        try:
            selected = matches_file(Path(candidate), configs, show_progress=True)
        except OSError as exc:
            typer.echo(f'Cannot match {candidate}: {exc}', err=True)
            raise typer.Exit(code=2) from exc

        if selected:
            matched = True

            if path is None:
                typer.echo(candidate)

    raise typer.Exit(code=0 if matched else 1)
