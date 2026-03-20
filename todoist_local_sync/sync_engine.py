from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .database import Database
from .todoist_api import TodoistSyncAPI

DEFAULT_RESOURCE_TYPES = ["projects", "sections", "items", "labels", "notes"]
COMPLETED_TASKS_SYNC_STATE_KEY = "completed_tasks_sync_until"
COMPLETED_TASKS_OVERLAP = timedelta(minutes=5)
MAX_COMPLETED_TASKS_WINDOW = timedelta(days=90)
COMPLETION_EVENTS_SYNC_STATE_KEY = "completion_events_sync_until"
COMPLETION_EVENTS_OVERLAP = timedelta(minutes=5)
MAX_ACTIVITY_WINDOW = timedelta(days=1)


@dataclass(frozen=True)
class SyncResult:
    previous_sync_token: str
    next_sync_token: str
    applied_counts: dict[str, int]
    full_sync: bool
    completed_tasks_since: str
    completed_tasks_until: str
    completed_tasks_count: int
    completion_events_since: str
    completion_events_until: str
    completion_events_count: int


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
        completed_since, completed_until, completed_tasks_count = self._sync_completed_tasks(
            full=full
        )
        events_since, events_until, completion_events_count = self._sync_completion_events(
            full=full
        )

        return SyncResult(
            previous_sync_token=previous_sync_token,
            next_sync_token=next_sync_token,
            applied_counts=applied_counts,
            full_sync=(previous_sync_token == "*"),
            completed_tasks_since=completed_since.isoformat().replace("+00:00", "Z"),
            completed_tasks_until=completed_until.isoformat().replace("+00:00", "Z"),
            completed_tasks_count=completed_tasks_count,
            completion_events_since=events_since.isoformat().replace("+00:00", "Z"),
            completion_events_until=events_until.isoformat().replace("+00:00", "Z"),
            completion_events_count=completion_events_count,
        )

    def _sync_completed_tasks(self, *, full: bool) -> tuple[datetime, datetime, int]:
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

        self.database.set_state_value(COMPLETED_TASKS_SYNC_STATE_KEY, now.isoformat())
        return since, now, total_completed_tasks

    def _sync_completion_events(self, *, full: bool) -> tuple[datetime, datetime, int]:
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

        events = self.todoist_api.get_completion_events(date_from=since, date_to=now)
        if events:
            self.database.upsert_completion_events(events)

        self.database.set_state_value(COMPLETION_EVENTS_SYNC_STATE_KEY, now.isoformat())
        return since, now, len(events)
