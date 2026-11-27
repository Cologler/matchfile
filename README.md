# matchfile

Match, filter, scan, and optionally delete files against JSON rules combining filename or path patterns with file sizes and cryptographic hashes.

- **Flexible target matching**: Match against filename, stem, extension, or full path using literal equality, regex, path-aware `glob`, or `wildcard` patterns.
- **Fast content verification**: Check exact byte sizes and `md5`, `sha1`, or `sha256` digests. Size checks short-circuit before reading file data, and all required hashes are computed together in a single streaming pass.
- **Pipeline & directory modes**: Use as a quiet single-file predicate, a `stdin` path filter, or a depth-limited directory scanner.
- **Safe deletion**: Verify rules before deleting with `--delete`, skipping directory symlinks and Windows junctions during traversal.

## Installation

Requires Python 3.15 or later.

Install from GitHub:

```bash
uv tool install git+https://github.com/Cologler/matchfile
```

Or install from a local checkout:

```bash
uv tool install .
```

Or run directly inside the project checkout:

```bash
uv run matchfile --help
```

## Quick Start

Create a `rule.json` file:

```json
{
    "config": {
        "match_part": "name",
        "match_with": "glob",
        "ignorecase": true
    },
    "rules": {
        "*.txt": { "size": 3 },
        "readme.*": null
    }
}
```

Use it as a predicate, a pipeline filter, or a directory scanner:

```bash
# 1. Test a single file quietly (check exit code)
if matchfile -r rule.json sample.txt; then
    echo "Matched"
fi

# 2. Filter newline-delimited paths from stdin
ls | matchfile -r rule.json | other-command

# 3. Scan a directory (recursively up to 2 levels)
matchfile -r rule.json -s --max-depth 2 ./downloads
```

## Usage & Modes

`matchfile` operates in one of three input modes depending on `PATH` and `--scan`:

1. **Single-file predicate (`matchfile -r rule.json PATH`)**: Tests `PATH` quietly with no stdout unless `--delete` is enabled.
2. **Stdin pipeline (`matchfile -r rule.json`)**: When `PATH` is omitted, reads newline-delimited paths from `stdin` and prints matching paths in their original order and spelling. Running without `PATH` when `stdin` is an interactive terminal (TTY) exits with code `2`.
3. **Directory scanning (`matchfile -r rule.json -s PATH`)**: Scans directory `PATH` and prints matching file paths relative to `PATH` using `/` separators (without the `PATH` prefix). Does not read `stdin`.

Pass multiple rule files by repeating `-r` / `--rule`; rules across all files are combined with OR.

### Input & Output Matrix

| Input mode | Default stdout | `--abspath` | `--delete` | `--delete --abspath` |
| --- | --- | --- | --- | --- |
| `PATH` (file) | *(quiet)* | *(quiet)* | `Deleting: <path>` | `Deleting: <abs-path>` |
| `stdin` | `<input-line>` | `<abs-path>` | `Deleting: <input-line>` | `Deleting: <abs-path>` |
| `--scan PATH` | `<rel-path>` (`/`) | `<abs-path>` | `Deleting: <rel-path>` (`/`) | `Deleting: <abs-path>` |

### Mode Details

- **Stdin filtering**: Trailing `\r` and `\n` characters are stripped per line. Empty lines, directories, and missing paths are skipped. Relative input paths are resolved against the current working directory.
- **Absolute output (`--abspath`)**: Converts emitted paths (including `Deleting: <path>` lines) to absolute paths with native OS separators without resolving symlinks.
- **Directory scanning (`--scan` / `-s`)**:
  - Scans only direct files in `PATH` by default (`--max-depth 0`).
  - `--recursive` / `-R` scans all subdirectory levels.
  - `--max-depth N` limits traversal to `N` subdirectory levels (`0` = direct files only, `1` = direct files + immediate subdirectories, etc.) and takes precedence over `--recursive`.
  - `--recursive` and `--max-depth` require `--scan`; negative depths are rejected.
  - Hidden files are included, and matches are emitted in traversal order without sorting.
  - Directory symlinks and Windows junctions are not traversed, preventing cycles. Symlinks pointing to files are matched as files, and `--delete` removes the symlink itself rather than its target.
- **Deletion (`--delete`)**: Deletes a file only after its content rule matches, leaving unmatched files and directories untouched. Writes and flushes `Deleting: <path>` to `stdout` before unlinking; if writing to `stdout` fails (for example, a broken pipe), the command aborts before deleting the file.
- **Progress output**: Hash progress is displayed on `stderr` only when `stderr` is a terminal, keeping `stdout` clean for pipelines. Size-only rules do not display progress.

## CLI Reference

| Option / Argument | Default | Description |
| --- | --- | --- |
| `PATH` | *(none)* | File to test, or directory with `--scan`. Omit to read paths from `stdin`. |
| `-r`, `--rule` | *(required)* | Path to a JSON rule file. Repeat to combine multiple rule files with OR. |
| `-s`, `--scan` | `false` | Scan directory `PATH` and print relative matching paths. |
| `-R`, `--recursive` | `false` | Scan all subdirectory levels (requires `--scan`). |
| `--max-depth` | *(none)* | Scan at most `N` (`>= 0`) subdirectory levels; overrides `-R` (requires `--scan`). |
| `--delete` | `false` | Delete matching files after verification and print `Deleting: <path>` before unlinking. |
| `--exit-zero` | `false` | Exit with `0` when no files match; errors still exit with `2`. |
| `--abspath` | `false` | Convert output paths to absolute paths using native separators (without resolving symlinks). |

## Exit Codes & Error Handling

| Exit Code | Meaning |
| --- | --- |
| `0` | At least one file matched (file, `stdin`, or `--scan` mode), or no matches found with `--exit-zero`. |
| `1` | Completed normally with no matches (unless `--exit-zero` is set). |
| `2` | Invalid arguments, invalid rule configuration, directory traversal error, `stdout` write error, or any file read/deletion error. |

- All rule files are loaded, validated, and compiled before any matching or deletion begins.
- If reading or deleting an individual file fails, the error is written to `stderr` and processing continues for remaining files. Any per-file error causes the command to exit with `2` after all files finish, even if other files matched or `--exit-zero` is set. Earlier successful deletions remain completed.
- Output write errors (such as a broken pipe), `stdin` read errors, and directory enumeration errors stop processing immediately and exit with `2`.

## Rule File Format

A rule file is a JSON object with a required `rules` object and an optional `config` object:

```json
{
    "config": {
        "match_part": "name",
        "match_with": "glob",
        "ignorecase": true
    },
    "rules": {
        "*.txt": { "size": 3 },
        "readme.*": null
    }
}
```

### `config` Options

Settings in `config` apply to every key in that file's `rules` object. Unknown fields, invalid option values, wrong types, or invalid regular expressions exit with code `2`.

| Option | Default | Description |
| --- | --- | --- |
| `match_part` | `"name"` | Portion of the file path tested against each rule key (`name`, `path`, `stem`, `ext`). |
| `match_with` | `"equal"` | How each rule key is matched (`equal`, `regex`, `glob`, `wildcard`). |
| `ignorecase` | `false` | Case-insensitive key matching, independent of OS defaults. |

#### `match_part` Values

For `/data/archive.tar.gz`:

| Value | Selected text | Notes |
| --- | --- | --- |
| `name` | `archive.tar.gz` | Filename with extension. |
| `path` | `/data/archive.tar.gz` | Absolute path using `/` separators; relative paths are made absolute without resolving symlinks. |
| `stem` | `archive.tar` | Filename without its final suffix. |
| `ext` | `.gz` | Final suffix including the leading `.` (empty string `""` if none). |

#### `match_with` Values

| Value | Behavior |
| --- | --- |
| `equal` | Exact full-string comparison against the selected text. |
| `regex` | Full-string regular expression match (`fullmatch`) against the selected text. |
| `glob` | Path-aware wildcards (`/` separators even on Windows). `*` does not cross `/`; `**` spans directories; matches names starting with `.`. |
| `wildcard` | String wildcards (`*`, `?`, `[abc]`, `[!abc]`); `*` can cross `/`. |

For example, `*.txt` matches `/dir/sample.txt` in `wildcard` mode, but not in `glob` mode (use `**/*.txt` for `glob`).

### Content Rules

Every key in `rules` that matches a file contributes its content rule. Matching rules—including across multiple `-r` files—are combined with OR. If no key matches the file, the file does not match.

#### Object Rules (AND)

A JSON object content rule requires all listed conditions to match. Supported keys are `size`, `md5`, `sha1`, and `sha256` (hash comparisons are case-insensitive; `{}` matches any selected file; `size` requires an integer and rejects JSON booleans):

Hash values must contain exactly 32 (`md5`), 40 (`sha1`), or 64 (`sha256`) ASCII hexadecimal characters (`0-9`, `a-f`, `A-F`). This also applies to shorthand strings. Wrong lengths, whitespace, prefixes, and other characters are configuration errors (exit code `2`) detected before any matching or deletion.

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

#### Shorthand & Array Rules

| Rule value | Behavior |
| --- | --- |
| `null` | Matches any content for files selected by the key. |
| Integer | Matches exact file size in bytes (JSON booleans are rejected). |
| String (32, 40, or 64 chars) | Matches `md5`, `sha1`, or `sha256` hex digest respectively (case-insensitive). Other lengths or non-hex characters are configuration errors. |
| Array | Matches if any element rule matches (OR). May contain objects and nested arrays; `[]` never matches. |

Example combining path globbing, object rules, and array OR rules:

```json
{
    "config": {
        "match_part": "path",
        "match_with": "glob"
    },
    "rules": {
        "**/cache/*.tmp": null,
        "**/downloads/*.bin": [
            { "size": 0 },
            {
                "size": 3,
                "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
            }
        ]
    }
}
```

## Development

```powershell
uv sync --group dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
pyright
uv build
```
