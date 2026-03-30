from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from .config import Settings
from .database import Database
from .sync_engine import SyncEngine
from .todoist_api import TodoistSyncAPI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local Todoist sync via the Sync API.")
    parser.add_argument(
        "--env-file",
        default=".env",
        help="Path to the .env file containing TODOIST_API_TOKEN.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init", help="Initialize the local database.")

    sync_parser = subparsers.add_parser("sync", help="Run a sync against Todoist.")
    sync_parser.add_argument(
        "--full",
        action="store_true",
        help="Force a full sync using sync_token='*'.",
    )
    sync_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON output.",
    )
    sync_parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable informational logs.",
    )

    subparsers.add_parser("status", help="Show local database status.")
    return parser


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logger = logging.getLogger(__name__)
    parser = build_parser()
    args = parser.parse_args()
    if getattr(args, "verbose", False):
        logging.getLogger().setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    try:
        settings = Settings.from_env(Path(args.env_file))
        database = Database(settings.db_path)
        engine = SyncEngine(
            database=database,
            todoist_api=TodoistSyncAPI(
                api_token=settings.todoist_api_token,
                base_url=settings.sync_api_url,
                completed_tasks_url=settings.completed_tasks_api_url,
                activity_url=settings.activity_api_url,
                timeout_seconds=settings.request_timeout_seconds,
            ),
            completed_lookback_days=settings.completed_lookback_days,
            activity_lookback_days=settings.activity_lookback_days,
        )

        if args.command == "init":
            engine.initialize()
            print(f"Initialized database at {settings.db_path}")
            return

        if args.command == "sync":
            engine.initialize()
            result = engine.sync(full=args.full)
            payload = {
                "full_sync": result.full_sync,
                "previous_sync_token": result.previous_sync_token,
                "next_sync_token": result.next_sync_token,
                "applied_counts": result.applied_counts,
                "completed_tasks_count": result.completed_tasks_count,
                "completed_tasks_error": result.completed_tasks_error,
                "completed_tasks_since": result.completed_tasks_since,
                "completed_tasks_until": result.completed_tasks_until,
                "completion_events_count": result.completion_events_count,
                "completion_events_error": result.completion_events_error,
                "completion_events_since": result.completion_events_since,
                "completion_events_until": result.completion_events_until,
                "db_path": str(settings.db_path),
            }
            if args.json:
                print(json.dumps(payload, indent=2, sort_keys=True))
            else:
                print(format_sync_result(payload))
            return

        if args.command == "status":
            engine.initialize()
            counts = database.get_counts()
            print(
                json.dumps(
                    {
                        "db_path": str(settings.db_path),
                        "sync_token_present": database.get_sync_token() is not None,
                        "completed_tasks_sync_present": database.get_state_value(
                            "completed_tasks_sync_until"
                        )
                        is not None,
                        "completion_events_sync_present": database.get_state_value(
                            "completion_events_sync_until"
                        )
                        is not None,
                        "counts": counts,
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            return

        parser.error(f"Unsupported command: {args.command}")
    except Exception as exc:
        logger.error("%s: %s", type(exc).__name__, exc)
        raise SystemExit(1) from None


def format_sync_result(payload: dict[str, object]) -> str:
    applied_counts = payload["applied_counts"]
    if not isinstance(applied_counts, dict):
        raise TypeError("applied_counts must be a dictionary")

    completed_tasks_error = payload["completed_tasks_error"] or "-"
    completion_events_error = payload["completion_events_error"] or "-"
    status = "partial" if completed_tasks_error != "-" or completion_events_error != "-" else "ok"
    return (
        "sync "
        f"{status} "
        f"full={str(payload['full_sync']).lower()} "
        f"active_items={applied_counts.get('items', 0)} "
        f"active_projects={applied_counts.get('projects', 0)} "
        f"active_sections={applied_counts.get('sections', 0)} "
        f"active_notes={applied_counts.get('notes', 0)} "
        f"active_labels={applied_counts.get('labels', 0)} "
        f"completed_tasks={payload['completed_tasks_count']} "
        f"completion_events={payload['completion_events_count']} "
        f"db={payload['db_path']}"
    )


if __name__ == "__main__":
    main()
