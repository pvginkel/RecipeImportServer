"""OpenAI, which writes the drafts: the model's answer by a JSON schema."""

import base64
from collections.abc import Sequence
from typing import Any

import openai
from openai.types.responses import (
    EasyInputMessageParam,
    ImageDetail,
    ResponseInputImageParam,
    ResponseInputMessageContentListParam,
    ResponseInputTextParam,
)

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException, describe_unset
from app.services.health_service import CheckResult, CheckStatus, HealthService

# How long the model may take over an answer, and the readiness check's own call
REQUEST_TIMEOUT_SECONDS = 300.0
CHECK_TIMEOUT_SECONDS = 2.0

# A photo is seen at its own resolution: the box of a picture, in the photo's
# own pixels, lands on it so, and a handwritten word is read at its finest
_PHOTO_DETAIL: ImageDetail = "original"


class OpenAIService:
    """Calls OpenAI with the service's key, on the models the settings name.

    A call with photos goes to the photos model, any other to the model.

    Without the key the service calls nothing: its readiness check reports
    OpenAI as disabled, and each call refuses, naming the key.
    """

    def __init__(
        self,
        api_key: str | None,
        model: str,
        photos_model: str,
        health_service: HealthService,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.photos_model = photos_model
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
        photos: Sequence[tuple[str, bytes]] = (),
    ) -> str:
        """The model's answer to text and photos, JSON that follows schema (structured outputs).

        Each photo is a caption and a JPEG the model sees, after the text, in
        their order; with photos, the photos model answers. OpenAI is asked to
        store nothing of the call: the service reads none back, and a photo is
        kept nowhere.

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
                    model=self.photos_model if photos else self.model,
                    instructions=instructions,
                    input=[_message(text, photos)],
                    store=False,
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


def _message(text: str, photos: Sequence[tuple[str, bytes]]) -> EasyInputMessageParam:
    """The user's message: the text, then each photo's caption and its image."""
    content: ResponseInputMessageContentListParam = [
        ResponseInputTextParam(type="input_text", text=text)
    ]
    for caption, jpeg in photos:
        content.append(ResponseInputTextParam(type="input_text", text=caption))
        content.append(
            ResponseInputImageParam(
                type="input_image",
                image_url="data:image/jpeg;base64,"
                + base64.b64encode(jpeg).decode("ascii"),
                detail=_PHOTO_DETAIL,
            )
        )
    return EasyInputMessageParam(role="user", content=content)


def _cause(exc: openai.APIError) -> str:
    if isinstance(exc, openai.APIStatusError):
        return f"OpenAI answered {exc.status_code}: {exc.message}"
    return f"OpenAI could not be reached: {exc}"
