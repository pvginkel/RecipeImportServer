"""The board's lists and Trello's readiness check, on the test board."""

from collections.abc import Callable
from typing import Any

import pytest
from flask.testing import FlaskClient

from app.app_config import AppSettings
from app.services.container import ServiceContainer
from trello_board import Board

# Created in this order, the board's order is not the names' order
_OPEN_LISTS = ["Vis", "Pasta", "Soep"]
_ARCHIVED_LIST = "Archief"

# A token Trello knows nothing of
_WRONG_TOKEN = "0" * 64


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestBoardLists:
    def test_answers_the_open_lists_in_the_boards_order(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
    ) -> None:
        board.ensure_open_lists(_OPEN_LISTS)
        board.ensure_archived_list(_ARCHIVED_LIST)
        expected = board.open_list_names()
        assert expected != sorted(expected)

        response = oidc_client.get(
            "/api/board/lists", headers=_bearer(generate_test_jwt(roles=["user"]))
        )

        assert response.status_code == 200
        assert response.json == {"lists": expected}
        assert _ARCHIVED_LIST not in expected
        _assert_holds_no_secret(response.get_data(as_text=True), board)


class TestBoardListsWithAWrongToken:
    @pytest.fixture
    def test_app_settings(self, test_app_settings: AppSettings) -> AppSettings:
        return test_app_settings.model_copy(update={"trello_token": _WRONG_TOKEN})

    def test_answers_502_saying_trello_refused(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
    ) -> None:
        response = oidc_client.get(
            "/api/board/lists", headers=_bearer(generate_test_jwt(roles=["user"]))
        )

        assert response.status_code == 502
        json: dict[str, Any] = response.json or {}
        assert json["code"] == "EXTERNAL_SERVICE_ERROR"
        assert json["error"].startswith(
            "Cannot read the board's lists because external service failed: "
            "Trello answered 401"
        )
        _assert_holds_no_secret(response.get_data(as_text=True), board)

    def test_readyz_reports_trello_failing_and_stays_in_service(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        # The app under test starts no background services, which build the
        # service at boot
        container.trello_service()

        response = client.get("/health/readyz")

        assert response.status_code == 200
        json: dict[str, Any] = response.json or {}
        assert json["status"] == "degraded"
        assert json["checks"]["trello"]["status"] == "error"
        assert json["checks"]["trello"]["critical"] is False
        assert "Trello answered 401" in json["checks"]["trello"]["detail"]


class TestTrelloReadiness:
    def test_readyz_reports_trello_ok_on_the_test_board(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        container.trello_service()

        response = client.get("/health/readyz")

        assert response.status_code == 200
        json: dict[str, Any] = response.json or {}
        assert json["status"] == "ok"
        assert json["checks"]["trello"] == {"status": "ok", "critical": False}


def _assert_holds_no_secret(body: str, board: Board) -> None:
    assert board.api_key not in body
    assert board.token not in body
