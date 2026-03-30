from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .database import Database
from .todoist_api import TodoistSyncAPI, TodoistTransientError

DEFAULT_RESOURCE_TYPES = ["projects", "sections", "items", "labels", "notes"]
COMPLETED_TASKS_SYNC_STATE_KEY = "completed_tasks_sync_until"
COMPLETED_TASKS_OVERLAP = timedelta(minutes=5)
MAX_COMPLETED_TASKS_WINDOW = timedelta(days=90)
COMPLETION_EVENTS_SYNC_STATE_KEY = "completion_events_sync_until"
COMPLETION_EVENTS_OVERLAP = timedelta(minutes=5)
MAX_ACTIVITY_WINDOW = timedelta(days=1)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SyncResult:
    previous_sync_token: str
    next_sync_token: str
    applied_counts: dict[str, int]
    full_sync: bool
    completed_tasks_since: str
    completed_tasks_until: str
    completed_tasks_count: int
    completed_tasks_error: str | None
    completion_events_since: str
    completion_events_until: str
    completion_events_count: int
    completion_events_error: str | None


class SyncEngine:
    def __init__(
        self,
        database: Database,
        todoist_api: TodoistSyncAPI,
        completed_lookback_days: int,
        activity_lookback_days: int,
    ) -> None:
        self.database = database
        self.todoist_api = todoist_api
        self.completed_lookback_days = completed_lookback_days
        self.activity_lookback_days = activity_lookback_days

    def initialize(self) -> None:
        self.database.initialize()

    def sync(self, full: bool = False) -> SyncResult:
        previous_sync_token = "*" if full else (self.database.get_sync_token() or "*")
        response = self.todoist_api.sync(
            sync_token=previous_sync_token,
            resource_types=DEFAULT_RESOURCE_TYPES,
        )

        applied_counts: dict[str, int] = {}
        for resource_name in DEFAULT_RESOURCE_TYPES:
            resources = response.get(resource_name, [])
            if isinstance(resources, list) and resources:
                self.database.upsert_resources(resource_name, resources)
            applied_counts[resource_name] = len(resources) if isinstance(resources, list) else 0

        next_sync_token = response["sync_token"]
        self.database.set_sync_token(next_sync_token)
        logger.info("Active sync completed")
        completed_since, completed_until, completed_tasks_count, completed_tasks_error = (
            self._sync_completed_tasks(full=full)
        )
        events_since, events_until, completion_events_count, completion_events_error = (
            self._sync_completion_events(full=full)
        )

        return SyncResult(
            previous_sync_token=previous_sync_token,
            next_sync_token=next_sync_token,
            applied_counts=applied_counts,
            full_sync=(previous_sync_token == "*"),
            completed_tasks_since=completed_since.isoformat().replace("+00:00", "Z"),
            completed_tasks_until=completed_until.isoformat().replace("+00:00", "Z"),
            completed_tasks_count=completed_tasks_count,
            completed_tasks_error=completed_tasks_error,
            completion_events_since=events_since.isoformat().replace("+00:00", "Z"),
            completion_events_until=events_until.isoformat().replace("+00:00", "Z"),
            completion_events_count=completion_events_count,
            completion_events_error=completion_events_error,
        )

    def _format_error(self, exc: Exception) -> str:
        return f"{type(exc).__name__}: {exc}"

    def _sync_completed_tasks(self, *, full: bool) -> tuple[datetime, datetime, int, str | None]:
        now = datetime.now(UTC)
        if full:
            since = now - timedelta(days=self.completed_lookback_days)
        else:
            stored_until = self.database.get_state_value(COMPLETED_TASKS_SYNC_STATE_KEY)
            if stored_until:
                since = (
                    datetime.fromisoformat(stored_until).astimezone(UTC) - COMPLETED_TASKS_OVERLAP
                )
            else:
                since = now - timedelta(days=self.completed_lookback_days)

        since = max(since, now - MAX_COMPLETED_TASKS_WINDOW)
        total_completed_tasks = 0
        window_start = since

        try:
            while window_start < now:
                window_end = min(window_start + MAX_COMPLETED_TASKS_WINDOW, now)
                completed_tasks = self.todoist_api.get_completed_tasks(
                    since=window_start,
                    until=window_end,
                )
                if completed_tasks:
                    self.database.upsert_completed_tasks(completed_tasks)
                    total_completed_tasks += len(completed_tasks)
                window_start = window_end
        except TodoistTransientError as exc:
            error_message = self._format_error(exc)
            logger.warning("Completed-task sync failed: %s", error_message)
            return since, now, total_completed_tasks, error_message

        self.database.set_state_value(COMPLETED_TASKS_SYNC_STATE_KEY, now.isoformat())
        logger.info("Completed-task sync completed")
        return since, now, total_completed_tasks, None

    def _sync_completion_events(
        self,
        *,
        full: bool,
    ) -> tuple[datetime, datetime, int, str | None]:
        now = datetime.now(UTC)
        if full:
            since = now - timedelta(days=self.activity_lookback_days)
        else:
            stored_until = self.database.get_state_value(COMPLETION_EVENTS_SYNC_STATE_KEY)
            if stored_until:
                since = (
                    datetime.fromisoformat(stored_until).astimezone(UTC) - COMPLETION_EVENTS_OVERLAP
                )
            else:
                since = now - timedelta(days=self.activity_lookback_days)

        since = max(since, now - MAX_ACTIVITY_WINDOW)

        try:
            events = self.todoist_api.get_completion_events(date_from=since, date_to=now)
            if events:
                self.database.upsert_completion_events(events)
        except TodoistTransientError as exc:
            error_message = self._format_error(exc)
            logger.warning("Completion-event sync failed: %s", error_message)
            return since, now, 0, error_message

        self.database.set_state_value(COMPLETION_EVENTS_SYNC_STATE_KEY, now.isoformat())
        logger.info("Completion-event sync completed")
        return since, now, len(events), None
