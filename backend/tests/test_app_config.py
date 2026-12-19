"""Tests of the app's settings as the environment gives them."""

import pytest

from app.app_config import AppEnvironment, AppSettings

_TRELLO_VARIABLES = ["TRELLO_API_KEY", "TRELLO_TOKEN", "TRELLO_BOARD_ID"]
_OPENAI_VARIABLES = ["OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_PHOTOS_MODEL"]


@pytest.fixture
def environment(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The process environment without the Trello and OpenAI variables."""
    for variable in _TRELLO_VARIABLES + _OPENAI_VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    return monkeypatch


def _load() -> AppSettings:
    return AppSettings.load(AppEnvironment(_env_file=None))


class TestAppSettings:
    def test_load_reads_trello_from_the_environment(
        self, environment: pytest.MonkeyPatch
    ):
        environment.setenv("TRELLO_API_KEY", "a-key")
        environment.setenv("TRELLO_TOKEN", "a-token")
        environment.setenv("TRELLO_BOARD_ID", "a-board")

        settings = _load()

        assert settings.trello_api_key == "a-key"
        assert settings.trello_token == "a-token"
        assert settings.trello_board_id == "a-board"

    def test_load_leaves_trello_unset_without_its_variables(
        self, environment: pytest.MonkeyPatch
    ):
        settings = _load()

        assert settings.trello_api_key is None
        assert settings.trello_token is None
        assert settings.trello_board_id is None

    def test_load_takes_an_empty_variable_as_unset(
        self, environment: pytest.MonkeyPatch
    ):
        for variable in _TRELLO_VARIABLES:
            environment.setenv(variable, "")

        settings = _load()

        assert settings.trello_api_key is None
        assert settings.trello_token is None
        assert settings.trello_board_id is None

    def test_the_boot_log_masks_the_key_and_the_token(self):
        settings = AppSettings(
            trello_api_key="a-key", trello_token="a-token", trello_board_id="a-board"
        )

        dump = settings.dump_for_logging()

        assert dump["trello_api_key"] == "***"
        assert dump["trello_token"] == "***"
        assert dump["trello_board_id"] == "'a-board'"

    def test_load_reads_openai_from_the_environment(
        self, environment: pytest.MonkeyPatch
    ):
        environment.setenv("OPENAI_API_KEY", "an-openai-key")
        environment.setenv("OPENAI_MODEL", "a-model")
        environment.setenv("OPENAI_PHOTOS_MODEL", "a-photos-model")

        settings = _load()

        assert settings.openai_api_key == "an-openai-key"
        assert settings.openai_model == "a-model"
        assert settings.openai_photos_model == "a-photos-model"

    def test_load_leaves_the_key_unset_and_the_models_their_defaults(
        self, environment: pytest.MonkeyPatch
    ):
        settings = _load()

        assert settings.openai_api_key is None
        assert settings.openai_model == "gpt-6-luna"
        assert settings.openai_photos_model == "gpt-6.3-astra"

    def test_load_takes_an_empty_openai_variable_as_unset(
        self, environment: pytest.MonkeyPatch
    ):
        for variable in _OPENAI_VARIABLES:
            environment.setenv(variable, "")

        settings = _load()

        assert settings.openai_api_key is None
        assert settings.openai_model == "gpt-6-luna"
        assert settings.openai_photos_model == "gpt-6.3-astra"

    def test_the_boot_log_masks_the_openai_key(self):
        settings = AppSettings(
            openai_api_key="an-openai-key",
            openai_model="a-model",
            openai_photos_model="a-photos-model",
        )

        dump = settings.dump_for_logging()

        assert dump["openai_api_key"] == "***"
        assert dump["openai_model"] == "'a-model'"
        assert dump["openai_photos_model"] == "'a-photos-model'"
