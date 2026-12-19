"""A task of the backend's, read at the task status route until it ends."""

import time
from typing import Any

from flask.testing import FlaskClient

# How often a task is read while it runs
_POLL_SECONDS = 1.0


def ended_task(
    client: FlaskClient, token: str, task_id: str, deadline_seconds: float
) -> dict[str, Any]:
    """The task's status once it has ended, read as its caller, token's holder."""
    deadline = time.perf_counter() + deadline_seconds
    while True:
        status = client.get(
            f"/api/tasks/{task_id}/status", headers={"Authorization": f"Bearer {token}"}
        )
        assert status.status_code == 200
        task: dict[str, Any] = status.json or {}
        if task["status"] in ("completed", "failed", "cancelled"):
            return task
        assert time.perf_counter() < deadline, f"Task {task_id} has not ended"
        time.sleep(_POLL_SECONDS)
