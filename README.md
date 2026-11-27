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
preserving their order and spelling. Relative input paths use the current directory.
Blank input lines, directories, and missing paths in stdin are skipped.

Use `--abspath` to convert output paths to absolute paths using native path
separators, without resolving symlinks. This applies to stdin filtering,
directory scanning, and `Deleted: <path>` messages. A single file predicate
remains quiet unless `--delete` is also used.

```bash
match -r rule.json -s --abspath ./downloads
```

Pass multiple rule files by repeating `--rule` or `-r`. They are combined with OR.
All configuration files are loaded and patterns compiled before matching.

Default exit codes:

- `0`: the file matched, or at least one stdin path matched.
- `1`: no files matched.
- `2`: invalid arguments, invalid configuration, or a file read/deletion error.

Use `--exit-zero` to return 0 when a completed run finds no matches. This
applies to file predicates, stdin filtering, scanning, and deletion mode.
Arguments, configuration, read, traversal, and deletion errors still return 2.
The option changes only the exit code; it does not change stdout or stderr.

File matching and deletion errors are reported on stderr without stopping later
files. After all input files have been processed, any such error makes the command
return 2, even if other files matched or `--exit-zero` is set. Directory enumeration
errors still stop traversal and return 2.

```bash
match -r rule.json -s --exit-zero ./downloads
```

Hash progress is shown on stderr when it is a terminal, keeping stdout usable in
pipelines. Size-only rules do not display progress.

## Directory Scanning

Use `--scan` / `-s` with a directory PATH to print matching files relative to
that directory. Output uses `/` separators, without the scan-root prefix.
Scanning does not consume stdin and requires an explicit directory argument.

```bash
match -r rule.json -s ./downloads
match -r rule.json -s -R ./downloads
match -r rule.json -s --max-depth 2 ./downloads
```

By default, only files directly inside PATH are scanned. `--recursive` / `-R`
enables all subdirectory levels. `--max-depth N` enables traversal up to N
subdirectory levels, even without `--recursive`:

- `0`: only files directly inside PATH.
- `1`: also include files directly inside immediate subdirectories.
- `2`: also include files two subdirectories below PATH.

An explicit depth limit takes precedence over `--recursive`. Recursion options
require `--scan`; negative depths are rejected. Discovered directory symlinks and
Windows junctions are not traversed, avoiding cycles. Hidden files are included.

Rules match each discovered file normally, so `match_part: "path"` still uses
the absolute path even though stdout contains relative paths. Files are emitted
in traversal order without sorting. Default exit codes remain 0 for any match, 1 for
no matches, and 2 for configuration, traversal, file-read, or deletion errors.

## Delete Matching Files

Add `--delete` to delete a file only after its content rule matches.
This option works with a file argument, stdin paths, and directory scanning:

```bash
match -r rule.json --delete file
ls | match -r rule.json --delete
match -r rule.json -s -R --delete ./downloads
```

Deletion mode writes `Deleted: <path>` to stdout only after each successful
deletion, including when a single file argument is used. Scanning uses paths
relative to the scan root; stdin uses the input path spelling. Without
`--delete`, the existing predicate and path-only output modes remain in effect.

Unmatched files and directories are kept. Recursion depth still limits which
files are considered. All rule files are validated before deletion starts.
A deletion failure is reported on stderr, and processing continues with later
files. The command returns exit code 2 after processing finishes; earlier
successful deletions remain completed.

## Configuration

A rule file contains a required `rules` mapping and optional `config` settings.
The old flat filename-to-rule format is no longer accepted.

```json
{
    "config": {
        "match_part": "name",
        "match_with": "glob",
        "ignorecase": true
    },
    "rules": {
        "*.txt": {"size": 3},
        "readme.*": null
    }
}
```

Settings apply to every key in that file. Missing settings default to
`match_part: "name"`, `match_with: "equal"`, and `ignorecase: false`.

For `/data/archive.tar.gz`, the supported `match_part` values select:

| Value | Selected text |
| --- | --- |
| `name` | `archive.tar.gz` |
| `path` | Absolute path using `/` separators |
| `stem` | `archive.tar` |
| `ext` | `.gz` |

Relative paths are made absolute for `path` matching without resolving symlinks.
Extension matching includes the leading dot; a filename without an extension
has an empty extension.

Supported `match_with` values:

- `equal`: compare the entire selected text literally.
- `regex`: match the entire selected text with a regular expression.
- `glob`: path-aware wildcards. `*` does not cross `/`; `**` can span
  directories. Wildcards also match names beginning with a dot.
- `wildcard`: string wildcards (`*`, `?`, `[abc]`, `[!abc]`);
  `*` can cross `/`.

For example, `*.txt` matches `dir/sample.txt` in `wildcard` mode, but not
in `glob` mode. Use `**/*.txt` for the latter. Path patterns use `/`
even on Windows. Case sensitivity is always controlled by `ignorecase`,
independently of operating-system defaults.

Unknown configuration fields, unknown option values, incorrect types, and
invalid regular expressions are configuration errors and exit with code 2.

## Content Rules

Every matching key contributes its content rule. Those rules are combined with
OR, including matches from different configuration files.

A dictionary content rule combines its named rules with AND. Supported names
are `size` (bytes), `md5`, `sha1`, and `sha256`:

```json
{
    "rules": {
        "sample.txt": {
            "size": 3,
            "md5": "900150983cd24fb0d6963f7d28e17f72",
            "sha1": "a9993e364706816aba3e25717850c26c9cd0d89d",
            "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        }
    }
}
```

An empty dictionary content rule matches any selected file. Unknown rule names
and invalid parameter types raise ValueError during parsing and exit with code 2.
The named `size` rule requires an integer; a JSON boolean is not accepted.

Shorthand content rules remain supported:

- `null`: match any content.
- Integer: match the file size in bytes.
- String of length 32, 40, or 64: match MD5, SHA1, or SHA256 respectively.
  Other string lengths are configuration errors and exit with code 2.
- Array: match any contained rule (OR); arrays may contain dictionaries and
  nested arrays. An empty array never matches.

Hash comparisons ignore letter case. For compatibility with cleanup-ads.py,
standalone JSON `true` and `false` content rules act as sizes 1 and 0 respectively.
A file for which no keys match never matches, unlike a selected `null` rule.

All hash algorithms needed for the selected content rules are calculated together
during one streaming read, even across overlapping keys and multiple configurations.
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
