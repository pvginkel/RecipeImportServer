"""The golden check: each golden page drafted as a client drafts it, against its card.

Every page in the golden folder is sent to the draft route, gzipped, with its
canonical link, by a holder of the user role, and its task is read at the task
status route until it ends. The draft is compared with the page's kept card by
field (``comparison.py``), a page not in Dutch with the grader's verdicts on its
lines (``grader.py``), and its list is one of the test board's. A page
without its kept card fails. Run with ``GOLDEN_WRITE_MISSING_CARDS=1``, the
check first writes such a page's card beside it from the draft, in the kept
cards' shape, for a person to read and keep; the page is checked on the next
run.
"""

import gzip
import json
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from app.app import App
from app.app_config import AppSettings
from comparison import differences, in_dutch, translated_differences
from grader import Grader
from kept_cards import KeptCard, golden_page_paths, read_description
from trello_board import Board

_WRITE_MISSING_CARDS = os.environ.get("GOLDEN_WRITE_MISSING_CARDS") == "1"

# How long a draft may take, and how often its task is read meanwhile
_DRAFT_DEADLINE_SECONDS = 600.0
_POLL_SECONDS = 1.0

_CANONICAL = re.compile(r"""<link\b[^>]*\brel=["']canonical["'][^>]*>""", re.I)
_HREF = re.compile(r"""\bhref=["']([^"']+)["']""", re.I)

# A key OpenAI knows nothing of
_WRONG_OPENAI_KEY = "sk-" + "0" * 48


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestDrafts:
    @pytest.mark.parametrize("page", golden_page_paths(), ids=lambda page: page.stem)
    def test_the_draft_is_the_pages_kept_card(
        self,
        page: Path,
        oidc_app: App,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
    ) -> None:
        card = page.with_suffix(".txt")
        if not card.exists() and not _WRITE_MISSING_CARDS:
            pytest.fail(
                f"{page.name} has no kept card, {card.name}. Run the check with "
                "GOLDEN_WRITE_MISSING_CARDS=1 to write one from a draft."
            )

        task = _draft(oidc_client, generate_test_jwt(roles=["user"]), page)

        assert task["status"] == "completed", task["error"]
        draft: dict[str, Any] = task["result"]
        drafted = read_description(draft["title"], draft["description"])
        if not card.exists():
            written = KeptCard(parts=drafted, picture=draft["picture"])
            card.write_bytes(written.text().encode("utf-8"))
            pytest.fail(
                f"{page.name} had no kept card: {card} is written from this "
                "draft, to read and keep. The page is checked on the next run."
            )
        assert draft["list"] in board.open_list_names()
        kept = KeptCard.read(card)
        html = page.read_bytes().decode("utf-8")
        if in_dutch(html):
            found = differences(kept.parts, kept.picture, drafted, draft["picture"])
        else:
            grader = Grader(oidc_app.container.openai_service())
            found = translated_differences(
                kept.parts, kept.picture, drafted, draft["picture"], grader
            )
        assert not found, f"{page.stem}'s draft differs from its kept card:\n" + (
            "\n".join(str(difference) for difference in found)
        )


class TestDraftWithAWrongOpenAIKey:
    @pytest.fixture
    def test_app_settings(self, test_app_settings: AppSettings) -> AppSettings:
        return test_app_settings.model_copy(
            update={"openai_api_key": _WRONG_OPENAI_KEY}
        )

    def test_the_task_fails_saying_openai_refused(
        self, oidc_client: FlaskClient, generate_test_jwt: Callable[..., str]
    ) -> None:
        task = _draft(
            oidc_client, generate_test_jwt(roles=["user"]), golden_page_paths()[0]
        )

        assert task["status"] == "failed"
        assert task["result"] is None
        assert task["error"].startswith(
            "Cannot write the draft because external service failed: "
            "OpenAI answered 401"
        )


def _draft(client: FlaskClient, token: str, page: Path) -> dict[str, Any]:
    """The task that drafted the page, read until it ended."""
    html = page.read_bytes().decode("utf-8")
    canonical = _CANONICAL.search(html)
    href = _HREF.search(canonical[0]) if canonical else None
    assert href, f"{page.name} names no canonical link, the page's link"
    body = gzip.compress(json.dumps({"link": href[1], "html": html}).encode("utf-8"))

    started = client.post(
        "/api/drafts/page",
        data=body,
        headers={
            **_bearer(token),
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
        },
    )

    assert started.status_code == 202, started.get_data(as_text=True)
    task_id = (started.json or {})["task_id"]
    deadline = time.perf_counter() + _DRAFT_DEADLINE_SECONDS
    while True:
        status = client.get(f"/api/tasks/{task_id}/status", headers=_bearer(token))
        assert status.status_code == 200
        task: dict[str, Any] = status.json or {}
        if task["status"] in ("completed", "failed", "cancelled"):
            return task
        assert time.perf_counter() < deadline, f"{page.name}'s draft is not done"
        time.sleep(_POLL_SECONDS)
