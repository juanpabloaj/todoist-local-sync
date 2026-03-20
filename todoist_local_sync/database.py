from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

RESOURCE_TABLES = {
    "projects": "projects",
    "sections": "sections",
    "items": "tasks",
    "labels": "labels",
    "notes": "comments",
    "completed_tasks": "completed_tasks",
    "completion_events": "completion_events",
}


CREATE_TABLE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS sync_state (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY,
        content TEXT,
        parent_id TEXT,
        is_deleted INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sections (
        id TEXT PRIMARY KEY,
        project_id TEXT,
        name TEXT,
        is_deleted INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        project_id TEXT,
        section_id TEXT,
        content TEXT,
        description TEXT,
        priority INTEGER,
        due_date TEXT,
        checked INTEGER NOT NULL DEFAULT 0,
        is_deleted INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS labels (
        id TEXT PRIMARY KEY,
        name TEXT,
        color TEXT,
        is_deleted INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS comments (
        id TEXT PRIMARY KEY,
        task_id TEXT,
        project_id TEXT,
        content TEXT,
        is_deleted INTEGER NOT NULL DEFAULT 0,
        payload TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS completed_tasks (
        task_id TEXT NOT NULL,
        completed_at TEXT NOT NULL,
        project_id TEXT,
        section_id TEXT,
        parent_id TEXT,
        content TEXT,
        completed_by_uid TEXT,
        payload TEXT NOT NULL,
        synced_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (task_id, completed_at)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS completion_events (
        event_id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL,
        event_date TEXT NOT NULL,
        parent_project_id TEXT,
        parent_item_id TEXT,
        initiator_id TEXT,
        content TEXT,
        extra_data TEXT NOT NULL,
        payload TEXT NOT NULL,
        synced_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
)

CREATE_VIEW_STATEMENTS = (
    """
    CREATE VIEW IF NOT EXISTS task_history AS
    SELECT
        'active_task' AS source,
        t.id AS task_id,
        t.project_id AS project_id,
        t.section_id AS section_id,
        t.content AS content,
        t.due_date AS occurred_at,
        t.checked AS checked,
        t.is_deleted AS is_deleted,
        NULL AS event_id,
        t.payload AS raw_payload
    FROM tasks AS t
    UNION ALL
    SELECT
        'completed_task' AS source,
        ct.task_id AS task_id,
        ct.project_id AS project_id,
        ct.section_id AS section_id,
        ct.content AS content,
        ct.completed_at AS occurred_at,
        1 AS checked,
        0 AS is_deleted,
        NULL AS event_id,
        ct.payload AS raw_payload
    FROM completed_tasks AS ct
    UNION ALL
    SELECT
        'completion_event' AS source,
        ce.task_id AS task_id,
        ce.parent_project_id AS project_id,
        NULL AS section_id,
        ce.content AS content,
        ce.event_date AS occurred_at,
        1 AS checked,
        0 AS is_deleted,
        ce.event_id AS event_id,
        ce.payload AS raw_payload
    FROM completion_events AS ce
    """,
)


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as conn:
            for statement in CREATE_TABLE_STATEMENTS:
                conn.execute(statement)
            for statement in CREATE_VIEW_STATEMENTS:
                conn.execute(statement)

    def get_sync_token(self) -> str | None:
        return self.get_state_value("sync_token")

    def set_sync_token(self, sync_token: str) -> None:
        self.set_state_value("sync_token", sync_token)

    def get_state_value(self, key: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM sync_state WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else None

    def set_state_value(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_state(key, value)
                VALUES(?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def upsert_resources(self, resource_name: str, resources: list[dict[str, Any]]) -> None:
        if resource_name == "projects":
            self._upsert_projects(resources)
        elif resource_name == "sections":
            self._upsert_sections(resources)
        elif resource_name == "items":
            self._upsert_tasks(resources)
        elif resource_name == "labels":
            self._upsert_labels(resources)
        elif resource_name == "notes":
            self._upsert_comments(resources)

    def upsert_completed_tasks(self, tasks: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO completed_tasks(
                    task_id, completed_at, project_id, section_id, parent_id,
                    content, completed_by_uid, payload
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id, completed_at) DO UPDATE SET
                    project_id = excluded.project_id,
                    section_id = excluded.section_id,
                    parent_id = excluded.parent_id,
                    content = excluded.content,
                    completed_by_uid = excluded.completed_by_uid,
                    payload = excluded.payload,
                    synced_at = CURRENT_TIMESTAMP
                """,
                [
                    (
                        str(task["id"]),
                        task["completed_at"],
                        stringify(task.get("project_id")),
                        stringify(task.get("section_id")),
                        stringify(task.get("parent_id")),
                        task.get("content"),
                        stringify(task.get("completed_by_uid")),
                        json.dumps(task, ensure_ascii=True, sort_keys=True),
                    )
                    for task in tasks
                    if task.get("completed_at")
                ],
            )

    def upsert_completion_events(self, events: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO completion_events(
                    event_id, task_id, event_date, parent_project_id, parent_item_id,
                    initiator_id, content, extra_data, payload
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    task_id = excluded.task_id,
                    event_date = excluded.event_date,
                    parent_project_id = excluded.parent_project_id,
                    parent_item_id = excluded.parent_item_id,
                    initiator_id = excluded.initiator_id,
                    content = excluded.content,
                    extra_data = excluded.extra_data,
                    payload = excluded.payload,
                    synced_at = CURRENT_TIMESTAMP
                """,
                [
                    (
                        str(event["id"]),
                        str(event["object_id"]),
                        event["event_date"],
                        stringify(
                            event.get("parent_project_id") or event.get("v2_parent_project_id")
                        ),
                        stringify(event.get("parent_item_id") or event.get("v2_parent_item_id")),
                        stringify(event.get("initiator_id")),
                        extract_activity_content(event.get("extra_data")),
                        json.dumps(event.get("extra_data", {}), ensure_ascii=True, sort_keys=True),
                        json.dumps(event, ensure_ascii=True, sort_keys=True),
                    )
                    for event in events
                ],
            )

    def get_counts(self) -> dict[str, int]:
        with self.connect() as conn:
            counts: dict[str, int] = {}
            for _, table in RESOURCE_TABLES.items():
                counts[table] = conn.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchone()[
                    "count"
                ]
            return counts

    def _upsert_projects(self, resources: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO projects(id, content, parent_id, is_deleted, payload)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    content = excluded.content,
                    parent_id = excluded.parent_id,
                    is_deleted = excluded.is_deleted,
                    payload = excluded.payload,
                    updated_at = CURRENT_TIMESTAMP
                """,
                [
                    (
                        str(resource["id"]),
                        resource.get("name"),
                        stringify(resource.get("parent_id")),
                        bool_to_int(resource.get("is_deleted")),
                        json.dumps(resource, ensure_ascii=True, sort_keys=True),
                    )
                    for resource in resources
                ],
            )

    def _upsert_sections(self, resources: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO sections(id, project_id, name, is_deleted, payload)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    project_id = excluded.project_id,
                    name = excluded.name,
                    is_deleted = excluded.is_deleted,
                    payload = excluded.payload,
                    updated_at = CURRENT_TIMESTAMP
                """,
                [
                    (
                        str(resource["id"]),
                        stringify(resource.get("project_id")),
                        resource.get("name"),
                        bool_to_int(resource.get("is_deleted")),
                        json.dumps(resource, ensure_ascii=True, sort_keys=True),
                    )
                    for resource in resources
                ],
            )

    def _upsert_tasks(self, resources: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO tasks(
                    id, project_id, section_id, content, description, priority,
                    due_date, checked, is_deleted, payload
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    project_id = excluded.project_id,
                    section_id = excluded.section_id,
                    content = excluded.content,
                    description = excluded.description,
                    priority = excluded.priority,
                    due_date = excluded.due_date,
                    checked = excluded.checked,
                    is_deleted = excluded.is_deleted,
                    payload = excluded.payload,
                    updated_at = CURRENT_TIMESTAMP
                """,
                [
                    (
                        str(resource["id"]),
                        stringify(resource.get("project_id")),
                        stringify(resource.get("section_id")),
                        resource.get("content"),
                        resource.get("description"),
                        resource.get("priority"),
                        extract_due_date(resource.get("due")),
                        bool_to_int(resource.get("checked")),
                        bool_to_int(resource.get("is_deleted")),
                        json.dumps(resource, ensure_ascii=True, sort_keys=True),
                    )
                    for resource in resources
                ],
            )

    def _upsert_labels(self, resources: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO labels(id, name, color, is_deleted, payload)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    color = excluded.color,
                    is_deleted = excluded.is_deleted,
                    payload = excluded.payload,
                    updated_at = CURRENT_TIMESTAMP
                """,
                [
                    (
                        str(resource["id"]),
                        resource.get("name"),
                        stringify(resource.get("color")),
                        bool_to_int(resource.get("is_deleted")),
                        json.dumps(resource, ensure_ascii=True, sort_keys=True),
                    )
                    for resource in resources
                ],
            )

    def _upsert_comments(self, resources: list[dict[str, Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO comments(id, task_id, project_id, content, is_deleted, payload)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    task_id = excluded.task_id,
                    project_id = excluded.project_id,
                    content = excluded.content,
                    is_deleted = excluded.is_deleted,
                    payload = excluded.payload,
                    updated_at = CURRENT_TIMESTAMP
                """,
                [
                    (
                        str(resource["id"]),
                        stringify(resource.get("item_id")),
                        stringify(resource.get("project_id")),
                        resource.get("content"),
                        bool_to_int(resource.get("is_deleted")),
                        json.dumps(resource, ensure_ascii=True, sort_keys=True),
                    )
                    for resource in resources
                ],
            )


def bool_to_int(value: Any) -> int:
    return int(bool(value))


def stringify(value: Any) -> str | None:
    return None if value is None else str(value)


def extract_due_date(due: Any) -> str | None:
    if not isinstance(due, dict):
        return None
    return due.get("date") or due.get("datetime")


def extract_activity_content(extra_data: Any) -> str | None:
    if not isinstance(extra_data, dict):
        return None
    for key in ("content", "item_content", "object_content"):
        value = extra_data.get(key)
        if isinstance(value, str) and value:
            return value
    return None
