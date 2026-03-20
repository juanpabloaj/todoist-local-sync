from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DB_PATH = "data/todoist.db"
DEFAULT_SYNC_API_URL = "https://api.todoist.com/api/v1/sync"
DEFAULT_COMPLETED_TASKS_API_URL = (
    "https://api.todoist.com/api/v1/tasks/completed/by_completion_date"
)
DEFAULT_ACTIVITY_API_URL = "https://api.todoist.com/api/v1/activities"


def load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Settings:
    todoist_api_token: str
    db_path: Path
    sync_api_url: str
    completed_tasks_api_url: str
    activity_api_url: str
    request_timeout_seconds: float
    completed_lookback_days: int
    activity_lookback_days: int

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> Settings:
        load_dotenv(env_path or Path(".env"))

        token = os.getenv("TODOIST_API_TOKEN")
        if not token:
            raise ValueError("Missing TODOIST_API_TOKEN in environment or .env")

        db_path = Path(os.getenv("TODOIST_DB_PATH", DEFAULT_DB_PATH))
        sync_api_url = os.getenv("TODOIST_SYNC_API_URL", DEFAULT_SYNC_API_URL)
        completed_tasks_api_url = os.getenv(
            "TODOIST_COMPLETED_TASKS_API_URL",
            DEFAULT_COMPLETED_TASKS_API_URL,
        )
        activity_api_url = os.getenv("TODOIST_ACTIVITY_API_URL", DEFAULT_ACTIVITY_API_URL)
        timeout = float(os.getenv("TODOIST_HTTP_TIMEOUT_SECONDS", "30"))
        completed_lookback_days = int(os.getenv("TODOIST_COMPLETED_LOOKBACK_DAYS", "90"))
        activity_lookback_days = int(os.getenv("TODOIST_ACTIVITY_LOOKBACK_DAYS", "1"))

        return cls(
            todoist_api_token=token,
            db_path=db_path,
            sync_api_url=sync_api_url,
            completed_tasks_api_url=completed_tasks_api_url,
            activity_api_url=activity_api_url,
            request_timeout_seconds=timeout,
            completed_lookback_days=completed_lookback_days,
            activity_lookback_days=activity_lookback_days,
        )
