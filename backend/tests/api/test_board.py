"""Tests of the board's lists route that need no Trello, on the template's token fixtures.

What Trello answers is tested in the golden suite, on the test board.
"""

import pytest

from app.app_config import AppSettings

_TRELLO_SETTINGS = ["trello_api_key", "trello_token", "trello_board_id"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestBoardApi:
    def test_lists_need_a_token(self, oidc_client):
        response = oidc_client.get("/api/board/lists")

        assert response.status_code == 401

    def test_lists_refuse_an_invalid_token(self, oidc_client, generate_test_jwt):
        token = generate_test_jwt(roles=["user"], invalid_signature=True)

        response = oidc_client.get("/api/board/lists", headers=_bearer(token))

        assert response.status_code == 401

    @pytest.mark.parametrize("roles", [["pipeline"], ["admin"], []])
    def test_lists_refuse_a_token_without_user(
        self, oidc_client, generate_test_jwt, roles: list[str]
    ):
        token = generate_test_jwt(roles=roles)

        response = oidc_client.get("/api/board/lists", headers=_bearer(token))

        assert response.status_code == 403

    def test_lists_refuse_a_service_without_trello(
        self, oidc_client, generate_test_jwt
    ):
        token = generate_test_jwt(roles=["user"])

        response = oidc_client.get("/api/board/lists", headers=_bearer(token))

        assert response.status_code == 503
        assert response.json["code"] == "NOT_CONFIGURED"
        assert response.json["error"] == (
            "Cannot read the board's lists because TRELLO_API_KEY, TRELLO_TOKEN "
            "and TRELLO_BOARD_ID are not set"
        )
        assert response.json["details"] == {
            "message": "The service is not configured for this operation"
        }


@pytest.mark.parametrize(
    ("unset", "missing"),
    [
        pytest.param(["trello_board_id"], "TRELLO_BOARD_ID is", id="no board"),
        pytest.param(["trello_api_key"], "TRELLO_API_KEY is", id="no key"),
        pytest.param(["trello_token"], "TRELLO_TOKEN is", id="no token"),
        pytest.param(
            ["trello_api_key", "trello_board_id"],
            "TRELLO_API_KEY and TRELLO_BOARD_ID are",
            id="no key, no board",
        ),
    ],
)
class TestBoardApiPartlyConfigured:
    @pytest.fixture
    def test_app_settings(
        self, test_app_settings: AppSettings, unset: list[str]
    ) -> AppSettings:
        given = {name: f"a {name}" for name in _TRELLO_SETTINGS if name not in unset}
        return test_app_settings.model_copy(update=given)

    def test_lists_name_only_what_is_missing(
        self, oidc_client, generate_test_jwt, missing: str
    ):
        token = generate_test_jwt(roles=["user"])

        response = oidc_client.get("/api/board/lists", headers=_bearer(token))

        assert response.status_code == 503
        assert response.json["error"] == (
            f"Cannot read the board's lists because {missing} not set"
        )
