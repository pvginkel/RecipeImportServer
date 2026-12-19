"""OpenAI, which writes the drafts: the model's answer by a JSON schema."""

from typing import Any

import openai

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException, describe_unset
from app.services.health_service import CheckResult, CheckStatus, HealthService

# How long the model may take over an answer, and the readiness check's own call
REQUEST_TIMEOUT_SECONDS = 300.0
CHECK_TIMEOUT_SECONDS = 2.0


class OpenAIService:
    """Calls OpenAI with the service's key, on the model the settings name.

    Without the key the service calls nothing: its readiness check reports
    OpenAI as disabled, and each call refuses, naming the key.
    """

    def __init__(
        self, api_key: str | None, model: str, health_service: HealthService
    ) -> None:
        self.api_key = api_key
        self.model = model
        # Not critical: the release channel and the board's lists serve
        # without OpenAI
        health_service.register_check("openai", self.check_readiness, critical=False)

    def missing_settings(self) -> list[str]:
        """The names of the settings a call needs that are not set."""
        return ["OPENAI_API_KEY"] if self.api_key is None else []

    def answer(
        self,
        operation: str,
        instructions: str,
        text: str,
        schema_name: str,
        schema: dict[str, Any],
    ) -> str:
        """The model's answer to text, JSON that follows schema (structured outputs).

        Raises:
            NotConfiguredException: If the key is not set
            ExternalServiceException: If OpenAI cannot be reached, refuses, or
                does not finish its answer
        """
        missing = self.missing_settings()
        if missing:
            raise NotConfiguredException(operation, missing)
        try:
            with openai.OpenAI(
                api_key=self.api_key, timeout=REQUEST_TIMEOUT_SECONDS
            ) as client:
                response = client.responses.create(
                    model=self.model,
                    instructions=instructions,
                    input=text,
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": schema_name,
                            "schema": schema,
                            "strict": True,
                        }
                    },
                )
        except openai.APIError as exc:
            raise ExternalServiceException(operation, _cause(exc)) from exc
        if response.status != "completed":
            raise ExternalServiceException(
                operation,
                f"OpenAI left its answer {response.status}: "
                f"{response.incomplete_details}",
            )
        return response.output_text

    def check_readiness(self) -> CheckResult:
        """Readiness check: OpenAI answers for the model."""
        missing = self.missing_settings()
        if missing:
            return CheckResult(CheckStatus.DISABLED, describe_unset(missing))
        try:
            with openai.OpenAI(
                api_key=self.api_key, timeout=CHECK_TIMEOUT_SECONDS, max_retries=0
            ) as client:
                client.models.retrieve(self.model)
        except openai.APIError as exc:
            raise ExternalServiceException("reach the model", _cause(exc)) from exc
        return CheckResult(CheckStatus.OK)


def _cause(exc: openai.APIError) -> str:
    if isinstance(exc, openai.APIStatusError):
        return f"OpenAI answered {exc.status_code}: {exc.message}"
    return f"OpenAI could not be reached: {exc}"
