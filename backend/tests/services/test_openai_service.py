"""Tests of the OpenAI service that need no OpenAI: the service without its key.

What OpenAI answers is tested in the golden suite, on the environment's key.
"""

import pytest

from app import create_app
from app.app_config import AppSettings
from app.config import Settings
from app.exceptions import NotConfiguredException
from app.services.health_service import CheckStatus
from app.services.openai_service import OpenAIService


def _service(container, api_key: str | None) -> OpenAIService:
    return OpenAIService(
        api_key=api_key,
        model="gpt-6-luna",
        photos_model="gpt-6.3-astra",
        health_service=container.health_service(),
    )


class TestOpenAIService:
    def test_missing_settings_names_the_key_when_it_is_unset(self, container):
        assert _service(container, None).missing_settings() == ["OPENAI_API_KEY"]

    def test_missing_settings_names_nothing_with_the_key(self, container):
        assert _service(container, "a key").missing_settings() == []

    def test_answer_refuses_without_the_key(self, container):
        with pytest.raises(NotConfiguredException) as raised:
            _service(container, None).answer(
                "write the draft", "Answer.", "A page.", "draft", {"type": "object"}
            )

        assert raised.value.message == (
            "Cannot write the draft because OPENAI_API_KEY is not set"
        )
        assert raised.value.error_code == "NOT_CONFIGURED"

    def test_check_readiness_is_disabled_without_the_key(self, container):
        result = _service(container, None).check_readiness()

        assert result.status is CheckStatus.DISABLED
        assert result.detail == "OPENAI_API_KEY is not set"

    def test_readyz_reports_openai_disabled_and_stays_ok(self, client, container):
        # The app under test starts no background services, which build the
        # service at boot
        container.openai_service()

        response = client.get("/health/readyz")

        assert response.status_code == 200
        assert response.json["status"] == "ok"
        assert response.json["checks"]["openai"] == {
            "status": "disabled",
            "critical": False,
            "detail": "OPENAI_API_KEY is not set",
        }

    def test_the_service_takes_the_models_the_settings_name(
        self, test_app_settings: AppSettings, test_settings: Settings
    ):
        settings = test_app_settings.model_copy(
            update={"openai_model": "a-model", "openai_photos_model": "a-photos-model"}
        )
        app = create_app(
            test_settings, app_settings=settings, skip_background_services=True
        )
        try:
            service = app.container.openai_service()
            assert service.model == "a-model"
            assert service.photos_model == "a-photos-model"
        finally:
            app.container.lifecycle_coordinator().shutdown()

    def test_a_started_app_reports_openai_at_readyz(
        self, test_settings: Settings, test_app_settings: AppSettings
    ):
        app = create_app(test_settings, app_settings=test_app_settings)
        try:
            response = app.test_client().get("/health/readyz")
        finally:
            app.container.lifecycle_coordinator().shutdown()

        assert response.json["checks"]["openai"]["status"] == "disabled"
