# matchfile

A Typer CLI project using Python 3.15 and uv.

## Development

```powershell
uv sync
uv run matchfile --help
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv build
```

The CLI currently provides a help-only skeleton. Tests can be added as commands
are implemented.

Package versions are derived from Git history and version tags such as `v1.0.0`
using Hatchling and uv-dynamic-versioning.

