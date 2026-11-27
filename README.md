# matchfile

Match files against JSON rules using Python 3.15, uv, and Typer.

## Usage

Synchronize the environment with `uv sync --group dev`. Both `match` and
`matchfile` expose the same CLI; use `uv run match` inside the project.

```bash
ls | match -r rule.json | other-command

if match -r rule.json file; then
    echo "Matched"
fi

match -r first.json --rule second.json file
```

With a FILE argument, the command acts as a quiet predicate. Without FILE, it
reads newline-delimited paths from stdin and writes only matching paths to stdout,
preserving their order and spelling. Relative paths use the current directory.
Blank input lines, directories, and missing paths in stdin are skipped.

Pass multiple rule files by repeating `--rule` or `-r`. They are combined with OR.
All configuration files are loaded before matching.

Exit codes:

- `0`: the file matched, or at least one stdin path matched.
- `1`: no files matched.
- `2`: invalid arguments, invalid configuration, or a file read error.

Hash progress is shown on stderr when it is a terminal, keeping stdout usable in
pipelines. Size-only rules do not display progress.

## Rules

A configuration is a JSON object whose keys are exact, case-sensitive file
basenames:

```json
{
    "sample.txt": {
        "size": 3,
        "md5": "900150983cd24fb0d6963f7d28e17f72",
        "sha1": "a9993e364706816aba3e25717850c26c9cd0d89d",
        "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    },
    "other.txt": [123, {"sha1": "a9993e364706816aba3e25717850c26c9cd0d89d"}],
    "any-content.txt": null
}
```

A dictionary rule combines its named rules with AND. Supported names are
`size` (bytes), `md5`, `sha1`, and `sha256`. An empty dictionary matches any
file with that configured name. Unknown rule names and invalid parameter types
are configuration errors: parsing raises ValueError and the CLI exits with code 2.
The named `size` rule requires an integer; a JSON boolean is not accepted.

Legacy shorthand rules remain supported:

- `null`: match any content.
- Integer: match the file size in bytes.
- String of length 32, 40, or 64: match MD5, SHA1, or SHA256 respectively.
  Other string lengths are configuration errors and exit with code 2.
- Array: match any contained rule (OR); arrays may contain dictionaries and
  nested arrays. An empty array never matches.

Hash comparisons ignore letter case. For compatibility with cleanup-ads.py,
JSON `true` and `false` act as sizes 1 and 0 respectively. A filename absent
from all configurations never matches, unlike a filename with a `null` rule.

All hash algorithms needed for a file's selected rules are calculated together
during one streaming read, even across OR branches and multiple configurations.
Size checks can short-circuit before reading file contents.

## Development

```powershell
uv sync --group dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv build
```

Package versions are derived from Git history and version tags such as `v1.0.0`
using Hatchling and uv-dynamic-versioning.
