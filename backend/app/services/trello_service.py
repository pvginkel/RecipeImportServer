"""The recipe board on Trello: its lists."""

import logging

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException, describe_unset
from app.services.health_service import CheckResult, CheckStatus, HealthService

logger = logging.getLogger(__name__)

TRELLO_API_URL = "https://api.trello.com/1"

# How long a call to Trello may take, and the readiness check's own call
REQUEST_TIMEOUT_SECONDS = 10.0
CHECK_TIMEOUT_SECONDS = 2.0


class _TrelloList(BaseModel):
    name: str


_TRELLO_LISTS = TypeAdapter(list[_TrelloList])


class TrelloService:
    """Calls Trello as the service's member, on the board the settings name.

    The key and token travel in the Authorization header, never in a URL, so
    neither reaches a log line. Without the key, the token or the board the
    service reaches no board: its readiness check reports Trello as disabled,
    and each call refuses, naming what is missing.
    """

    def __init__(
        self,
        api_key: str | None,
        token: str | None,
        board_id: str | None,
        health_service: HealthService,
    ) -> None:
        self.api_key = api_key
        self.token = token
        self.board_id = board_id
        # Not critical: the release channel serves without Trello
        health_service.register_check("trello", self.check_readiness, critical=False)

    def board_lists(self) -> list[str]:
        """The names of the board's open lists, in the board's order.

        Raises:
            NotConfiguredException: If the key, the token or the board is not set
            ExternalServiceException: If Trello cannot be reached or refuses
        """
        operation = "read the board's lists"
        self._require_settings(operation)
        response = self._get(
            operation,
            f"/boards/{self.board_id}/lists",
            {"filter": "open", "fields": "name"},
            REQUEST_TIMEOUT_SECONDS,
        )
        try:
            lists = _TRELLO_LISTS.validate_json(response.content)
        except ValidationError as exc:
            raise ExternalServiceException(
                operation, f"Trello answered something other than lists: {exc}"
            ) from exc
        return [trello_list.name for trello_list in lists]

    def check_readiness(self) -> CheckResult:
        """Readiness check: Trello answers for the board."""
        missing = self.missing_settings()
        if missing:
            return CheckResult(CheckStatus.DISABLED, describe_unset(missing))
        self._get(
            "reach the board",
            f"/boards/{self.board_id}",
            {"fields": "id"},
            CHECK_TIMEOUT_SECONDS,
        )
        return CheckResult(CheckStatus.OK)

    def missing_settings(self) -> list[str]:
        """The names of the settings a call needs that are not set."""
        settings = {
            "TRELLO_API_KEY": self.api_key,
            "TRELLO_TOKEN": self.token,
            "TRELLO_BOARD_ID": self.board_id,
        }
        return [name for name, value in settings.items() if value is None]

    def _require_settings(self, operation: str) -> None:
        missing = self.missing_settings()
        if missing:
            raise NotConfiguredException(operation, missing)

    def _get(
        self, operation: str, path: str, params: dict[str, str], timeout: float
    ) -> httpx.Response:
        """GET a Trello resource, raising ExternalServiceException unless it answers 200."""
        authorization = (
            f'OAuth oauth_consumer_key="{self.api_key}", oauth_token="{self.token}"'
        )
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.get(
                    f"{TRELLO_API_URL}{path}",
                    params=params,
                    headers={"Authorization": authorization},
                )
        except httpx.HTTPError as exc:
            raise ExternalServiceException(
                operation, f"Trello could not be reached: {exc}"
            ) from exc
        if response.status_code != 200:
            raise ExternalServiceException(
                operation,
                f"Trello answered {response.status_code}: {response.text[:200]}",
            )
        return response
