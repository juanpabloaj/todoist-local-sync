# Repository Guidelines

## Project Structure & Module Organization

Core application code lives in `todoist_local_sync/`. Use `cli.py` as the entrypoint, `sync_engine.py` for sync orchestration, `todoist_api.py` for HTTP calls, `database.py` for SQLite persistence, and `config.py` for environment loading. Project metadata is in `pyproject.toml`. Runtime data is stored under `data/` and should not be committed.

## Build, Test, and Development Commands

- `python -m todoist_local_sync.cli init`: create the local SQLite database.
- `python -m todoist_local_sync.cli sync --full`: perform a full Todoist sync.
- `python -m todoist_local_sync.cli sync`: run an incremental sync using the saved `sync_token`.
- `python -m todoist_local_sync.cli status`: print local row counts and sync status.
- `python -m compileall todoist_local_sync`: quick syntax validation across the package.
- `ruff format .`: apply the canonical code format.
- `ruff check .`: run linting and import-order checks.

Run commands from the repository root.

## Coding Style & Naming Conventions

Target Python 3.11+ and keep code ASCII unless a file already requires Unicode. Use 4-space indentation, `snake_case` for functions and modules, `PascalCase` for classes, and short docstrings only where they add value. Keep comments in English and focused on non-obvious logic. Format with `ruff format` and lint with `ruff check`. Use neutral example data in docs, tests, and SQL snippets; do not include personal task names or private-looking content. Catch only expected exceptions that can be handled safely; do not use broad `except Exception` to downgrade unknown failures into warnings. Use `warning` only for expected, recoverable external failures, and use `error` for fatal command failures. Prefer small, single-purpose modules and preserve the current separation between config, API, database, and sync layers.

## Testing Guidelines

There is no test suite yet. Add tests under a top-level `tests/` directory using `pytest`, with files named `test_<module>.py`. Prioritize coverage for sync token handling, SQLite upserts, and API response mapping. Until pytest is added, run `python -m compileall todoist_local_sync` and the CLI commands above before opening a PR.

## Commit & Pull Request Guidelines

This repository has no existing commit history, so use concise imperative commit messages such as `Add incremental sync status command`. Keep commits focused. PRs should include a short summary, the commands you ran to verify the change, any schema or config changes, and sample CLI output when behavior changes.

## Security & Configuration Tips

Store credentials only in `.env`, using `TODOIST_API_TOKEN`. Do not commit `.env`, `data/todoist.db`, or any exported Todoist payloads. If you add new environment variables, document them in `README.md`.
