"""Tests of the Trello service that need no Trello: the service without its settings.

What Trello answers is tested in the golden suite, on the test board.
"""

import pytest

from app import create_app
from app.app_config import AppSettings
from app.config import Settings
from app.exceptions import NotConfiguredException
from app.services.health_service import CheckStatus
from app.services.trello_service import Cover, TrelloService


def _service(container, given: dict[str, str]) -> TrelloService:
    return TrelloService(
        api_key=given.get("api_key"),
        token=given.get("token"),
        board_id=given.get("board_id"),
        health_service=container.health_service(),
    )


_PARTLY_CONFIGURED = [
    pytest.param({}, "TRELLO_API_KEY, TRELLO_TOKEN and TRELLO_BOARD_ID are", id="none"),
    pytest.param(
        {"api_key": "a key", "token": "a token"}, "TRELLO_BOARD_ID is", id="no board"
    ),
    pytest.param(
        {"token": "a token", "board_id": "a board"}, "TRELLO_API_KEY is", id="no key"
    ),
    pytest.param(
        {"api_key": "a key", "board_id": "a board"}, "TRELLO_TOKEN is", id="no token"
    ),
    pytest.param(
        {"board_id": "a board"}, "TRELLO_API_KEY and TRELLO_TOKEN are", id="board only"
    ),
]


class TestTrelloService:
    @pytest.mark.parametrize(("given", "missing"), _PARTLY_CONFIGURED)
    def test_board_lists_refuses_naming_what_is_missing(
        self, container, given: dict[str, str], missing: str
    ):
        with pytest.raises(NotConfiguredException) as raised:
            _service(container, given).board_lists()

        assert raised.value.message == (
            f"Cannot read the board's lists because {missing} not set"
        )
        assert raised.value.error_code == "NOT_CONFIGURED"

    @pytest.mark.parametrize(("given", "missing"), _PARTLY_CONFIGURED)
    def test_list_id_refuses_naming_what_is_missing(
        self, container, given: dict[str, str], missing: str
    ):
        with pytest.raises(NotConfiguredException) as raised:
            _service(container, given).list_id("make the card", "Soep")

        assert raised.value.message == (
            f"Cannot make the card because {missing} not set"
        )

    @pytest.mark.parametrize(("given", "missing"), _PARTLY_CONFIGURED)
    def test_make_card_refuses_naming_what_is_missing(
        self, container, given: dict[str, str], missing: str
    ):
        cover = Cover(name="soep.jpg", data=b"a picture", mime_type="image/jpeg")

        with pytest.raises(NotConfiguredException) as raised:
            _service(container, given).make_card("a list", "Soep", "Soep.", cover)

        assert raised.value.message == (
            f"Cannot make the card because {missing} not set"
        )

    @pytest.mark.parametrize(
        ("given", "missing"),
        [
            pytest.param(
                {}, ["TRELLO_API_KEY", "TRELLO_TOKEN", "TRELLO_BOARD_ID"], id="none"
            ),
            pytest.param(
                {"api_key": "a key", "token": "a token"},
                ["TRELLO_BOARD_ID"],
                id="no board",
            ),
            pytest.param(
                {"api_key": "a key", "token": "a token", "board_id": "a board"},
                [],
                id="all",
            ),
        ],
    )
    def test_missing_settings_names_what_is_unset(
        self, container, given: dict[str, str], missing: list[str]
    ):
        assert _service(container, given).missing_settings() == missing

    @pytest.mark.parametrize(("given", "missing"), _PARTLY_CONFIGURED)
    def test_check_readiness_is_disabled_naming_what_is_missing(
        self, container, given: dict[str, str], missing: str
    ):
        result = _service(container, given).check_readiness()

        assert result.status is CheckStatus.DISABLED
        assert result.detail == f"{missing} not set"

    def test_readyz_reports_trello_disabled_and_stays_ok(self, client, container):
        # The app under test starts no background services, which build the
        # service at boot
        container.trello_service()

        response = client.get("/health/readyz")

        assert response.status_code == 200
        assert response.json["status"] == "ok"
        assert response.json["checks"]["trello"] == {
            "status": "disabled",
            "critical": False,
            "detail": "TRELLO_API_KEY, TRELLO_TOKEN and TRELLO_BOARD_ID are not set",
        }

    def test_a_started_app_reports_trello_at_readyz(
        self, test_settings: Settings, test_app_settings: AppSettings
    ):
        app = create_app(test_settings, app_settings=test_app_settings)
        try:
            response = app.test_client().get("/health/readyz")
        finally:
            app.container.lifecycle_coordinator().shutdown()

        assert response.json["checks"]["trello"]["status"] == "disabled"
