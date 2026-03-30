from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any
from urllib import error, parse, request

import httpx

RETRYABLE_HTTP_STATUS_CODES = {429, 502, 503, 504}
BACKOFF_SECONDS = (2, 5, 10, 20)


class TodoistTransientError(Exception):
    """Transient upstream failure that can be retried later."""


class TodoistSyncAPI:
    def __init__(
        self,
        api_token: str,
        base_url: str,
        completed_tasks_url: str,
        activity_url: str,
        timeout_seconds: float = 30,
    ) -> None:
        self.api_token = api_token
        self.base_url = base_url
        self.completed_tasks_url = completed_tasks_url
        self.activity_url = activity_url
        self.timeout_seconds = timeout_seconds

    def sync(
        self,
        *,
        sync_token: str,
        resource_types: list[str],
        commands: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "sync_token": sync_token,
            "resource_types": json.dumps(resource_types),
        }
        if commands:
            payload["commands"] = json.dumps(commands)

        body = parse.urlencode(payload).encode("utf-8")
        req = request.Request(
            self.base_url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_token}",
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "todoist-local-sync/0.1.0",
            },
        )
        with request.urlopen(req, timeout=self.timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))

    def get_completed_tasks(
        self,
        *,
        since: datetime,
        until: datetime,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        completed_tasks: list[dict[str, Any]] = []
        cursor: str | None = None

        while True:
            query_params = {
                "since": since.isoformat().replace("+00:00", "Z"),
                "until": until.isoformat().replace("+00:00", "Z"),
                "limit": str(limit),
            }
            if cursor:
                query_params["cursor"] = cursor

            req = request.Request(
                f"{self.completed_tasks_url}?{parse.urlencode(query_params)}",
                method="GET",
                headers={
                    "Authorization": f"Bearer {self.api_token}",
                    "Accept": "application/json",
                    "User-Agent": "todoist-local-sync/0.1.0",
                },
            )
            payload = self._urlopen_json(req)

            completed_tasks.extend(payload.get("items", []))
            cursor = payload.get("next_cursor")
            if not cursor:
                break

        return completed_tasks

    def get_completion_events(
        self,
        *,
        date_from: datetime,
        date_to: datetime,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        cursor: str | None = None

        with httpx.Client(
            headers={
                "Authorization": f"Bearer {self.api_token}",
                "Accept": "application/json",
                "User-Agent": "todoist-local-sync/0.1.0",
            },
            timeout=self.timeout_seconds,
        ) as client:
            while True:
                params = {
                    "object_event_types": json.dumps(["item:completed"]),
                    "date_from": date_from.isoformat().replace("+00:00", "Z"),
                    "date_to": date_to.isoformat().replace("+00:00", "Z"),
                    "limit": str(limit),
                }
                if cursor:
                    params["cursor"] = cursor

                payload = self._httpx_get_json(
                    client=client,
                    url=self.activity_url,
                    params=params,
                )

                events.extend(payload.get("results", []))
                cursor = payload.get("next_cursor")
                if not cursor:
                    break

        return events

    def _urlopen_json(self, req: request.Request) -> dict[str, Any]:
        for attempt, delay in enumerate(BACKOFF_SECONDS, start=1):
            try:
                with request.urlopen(req, timeout=self.timeout_seconds) as response:
                    return json.loads(response.read().decode("utf-8"))
            except error.HTTPError as exc:
                if exc.code not in RETRYABLE_HTTP_STATUS_CODES:
                    raise
                if attempt == len(BACKOFF_SECONDS):
                    raise TodoistTransientError(
                        f"Todoist returned HTTP {exc.code} for {req.full_url}"
                    ) from exc
                self._sleep_for_retry(delay=delay, retry_after=exc.headers.get("Retry-After"))
            except error.URLError as exc:
                if attempt == len(BACKOFF_SECONDS):
                    raise TodoistTransientError(
                        f"Todoist request failed for {req.full_url}: {exc.reason}"
                    ) from exc
                time.sleep(delay)

        with request.urlopen(req, timeout=self.timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))

    def _httpx_get_json(
        self,
        *,
        client: httpx.Client,
        url: str,
        params: dict[str, str],
    ) -> dict[str, Any]:
        for attempt, delay in enumerate(BACKOFF_SECONDS, start=1):
            try:
                response = client.get(url, params=params)
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                if status_code not in RETRYABLE_HTTP_STATUS_CODES:
                    raise
                if attempt == len(BACKOFF_SECONDS):
                    raise TodoistTransientError(
                        f"Todoist returned HTTP {status_code} for {exc.request.url}"
                    ) from exc
                self._sleep_for_retry(
                    delay=delay,
                    retry_after=exc.response.headers.get("Retry-After"),
                )
            except httpx.RequestError as exc:
                if attempt == len(BACKOFF_SECONDS):
                    raise TodoistTransientError(
                        f"Todoist request failed for {exc.request.url}: {exc}"
                    ) from exc
                time.sleep(delay)

        response = client.get(url, params=params)
        response.raise_for_status()
        return response.json()

    def _sleep_for_retry(self, *, delay: int, retry_after: str | None) -> None:
        if retry_after and retry_after.isdigit():
            time.sleep(int(retry_after))
            return
        time.sleep(delay)
