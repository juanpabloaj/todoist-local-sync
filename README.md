# Todoist Local Sync

Minimal MVP for keeping a local Todoist copy using the Sync API and SQLite.

## Requirements

- Python 3.11+
- A `.env` file containing `TODOIST_API_TOKEN`

If the host machine does not already provide a recent enough Python, `uv` can install and manage one for this project:

```bash
uv python install 3.12
uv venv --python 3.12
uv sync
```

After that, use the virtualenv interpreter or activate `.venv/`.

## Usage

```bash
python -m todoist_local_sync.cli init
python -m todoist_local_sync.cli sync --full
python -m todoist_local_sync.cli sync
python -m todoist_local_sync.cli sync --json
python -m todoist_local_sync.cli status
```

The `sync` command combines:

- active resource sync through `/api/v1/sync`
- completed task history sync through `/api/v1/tasks/completed/by_completion_date`
- completion event sync through `/api/v1/activities`

Completed tasks are stored in `completed_tasks`, while completion events are stored in `completion_events`. The activity endpoint is used to capture recurring-task completions that may not appear in the completed-task archive.

The sync process retries transient Todoist API failures such as `429`, `502`, `503`, and
`504` with backoff. If the completed-task or activity-event step still fails after retries,
the active sync can still succeed and the failed step will be retried on the next run without
advancing its watermark.

By default, `sync` emits a single-line summary suitable for cron and `journalctl`. Use
`--json` for structured output and `--verbose` to enable informational logs. Detailed
failure context stays in warning logs instead of the single-line summary.

## Development

Install development tools:

```bash
pip install -e '.[dev]'
```

Format and lint the codebase with Ruff:

```bash
ruff format .
ruff check .
```

## Optional environment variables

- `TODOIST_DB_PATH` to override the SQLite path. Default: `data/todoist.db`
- `TODOIST_SYNC_API_URL` to override the sync endpoint
- `TODOIST_COMPLETED_TASKS_API_URL` to override the completed-task endpoint
- `TODOIST_ACTIVITY_API_URL` to override the activity endpoint
- `TODOIST_HTTP_TIMEOUT_SECONDS` to override the HTTP timeout
- `TODOIST_COMPLETED_LOOKBACK_DAYS` to control the initial completed-task backfill. Default: `90`
- `TODOIST_ACTIVITY_LOOKBACK_DAYS` to control the initial activity-event backfill. Default: `1`

## Stored resources

- `projects`
- `sections`
- `tasks` from `items`
- `labels`
- `comments` from `notes`
- `completed_tasks` from the completed-task history endpoint
- `completion_events` from the activity log endpoint

Each row stores a few searchable columns plus the full JSON payload.

## Unified task history

The database creates a `task_history` view that combines:

- active task rows from `tasks`
- archived completions from `completed_tasks`
- recurring completion events from `completion_events`

Example:

```bash
sqlite3 -header -column data/todoist.db "
select source, task_id, content, project_id, occurred_at, checked
from task_history
where content = 'Example recurring task'
order by occurred_at desc;
"
```
