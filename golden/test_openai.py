"""OpenAI's readiness check, on the environment's key and on one OpenAI refuses."""

from typing import Any

import pytest
from flask.testing import FlaskClient

from app.app_config import AppSettings
from app.services.container import ServiceContainer

# It calls OpenAI: only golden-live runs it (pytest.ini)
pytestmark = pytest.mark.live

# A key OpenAI knows nothing of
_WRONG_KEY = "sk-" + "0" * 48


class TestOpenAIReadiness:
    def test_readyz_reports_openai_ok(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        # The app under test starts no background services, which build the
        # service at boot
        container.openai_service()

        response = client.get("/health/readyz")

        assert response.status_code == 200
        json: dict[str, Any] = response.json or {}
        assert json["status"] == "ok"
        assert json["checks"]["openai"] == {"status": "ok", "critical": False}


class TestOpenAIReadinessWithAWrongKey:
    @pytest.fixture
    def test_app_settings(self, test_app_settings: AppSettings) -> AppSettings:
        return test_app_settings.model_copy(update={"openai_api_key": _WRONG_KEY})

    def test_readyz_reports_openai_failing_and_stays_in_service(
        self, client: FlaskClient, container: ServiceContainer
    ) -> None:
        container.openai_service()

        response = client.get("/health/readyz")

        assert response.status_code == 200
        json: dict[str, Any] = response.json or {}
        assert json["status"] == "degraded"
        assert json["checks"]["openai"]["status"] == "error"
        assert json["checks"]["openai"]["critical"] is False
        assert "OpenAI answered 401" in json["checks"]["openai"]["detail"]
