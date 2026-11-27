# AGENTS.md

## Core Development Environment

- Use Python 3.15 and uv with the project-local `.venv`.
- Run and test locally on Windows. Use VS Code with the workspace settings in
  `.vscode/settings.json`.
- Build the CLI package with Hatchling and uv-dynamic-versioning. Derive package
  versions from Git history and tags such as `v1.0.0`; retain the dynamic version
  configuration in `pyproject.toml`.
- Use Typer for the CLI and pytest for tests. Manage dependencies through uv.

## Architecture Notes

- **Ownership and location:** `.agents/ARCHITECTURE.md` is owned and maintained
  solely by coding agents; humans do not manually maintain it. As a codebase
  grows, agents may split details into `.agents/architecture/` while keeping
  `.agents/ARCHITECTURE.md` as the entry point.
- **Content:** Record the codebase map (entry points, module responsibilities,
  and key flows), architectural boundaries and invariants, and design rationale
  explaining why decisions were made rather than restating what the code already
  shows.
- **Maintenance:** Read `.agents/ARCHITECTURE.md` when orienting in the
  repository, and freely create, update, reorganize, or prune it as the codebase
  evolves. Update or remove stale entries when structure, invariants, or design
  decisions change so it reflects the current codebase.
- **Version control:** Commit `.agents/ARCHITECTURE.md` (and any files under
  `.agents/architecture/`) to the repository so it is versioned and shared
  across sessions; do not add it to `.gitignore`.

## Python Preferences

- **Scope and precedence:** Treat these as personal preferences adapted to this
  project. Follow the user's current instructions, respect applicable project
  configuration, and preserve existing API contracts. Apply preferences within
  the requested scope and avoid unrelated style changes.
- **Fixed-key dictionaries:** Always explicitly define and use a `TypedDict`
  for dictionaries with fixed keys.
- **Thread safety:** Always reason about multithreaded race conditions as if
  the GIL were absent, regardless of the project's Python version, interpreter
  build, or runtime GIL setting. Do not rely on the GIL or incidental atomicity
  of built-in operations for correctness. Use explicit synchronization or
  thread-safe abstractions for shared mutable state, including compound
  read-modify-write and check-then-act operations.
- **Blank lines around statement blocks:** Place a blank line before and after a
  statement block, such as an `if` or `try` statement. If variables declared
  immediately before the block are used only by it, treat their declarations as
  part of the block and place the leading blank line before them. If cleanup
  immediately follows for objects associated with that block, treat it as part
  of the block and place the trailing blank line after it.
- **Parameter validation:** Place a blank line after the parameter validation
  code in a function body.
- **Multiline function parameters:** When function parameters span multiple
  lines, indent the parameters by two indentation levels and the closing
  parenthesis by one indentation level relative to the `def` statement.
  Append the following comment to the closing line of the function header:

  `# fmt: skip  # Preserve the project's multiline parameter indentation.`
- **Type checking:** Require changes to pass Pyright checks if Pyright is
  available on the system.
- **Ruff:** Require changes to pass Ruff lint and format checks using the
  configuration in `pyproject.toml`.
