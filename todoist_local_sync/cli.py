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

    subparsers.add_parser("status", help="Show local database status.")
    return parser


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logger = logging.getLogger(__name__)
    parser = build_parser()
    args = parser.parse_args()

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
            print(
                json.dumps(
                    {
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
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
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


if __name__ == "__main__":
    main()
