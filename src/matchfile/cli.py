"""Command-line entry point for matchfile."""

import typer

app = typer.Typer()


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context) -> None:
    """Run matchfile."""

    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
