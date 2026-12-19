"""The recipe board on Trello: its lists, and the cards made on them."""

import logging
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core_exceptions import ExternalServiceException
from app.exceptions import (
    InvalidOperationException,
    NotConfiguredException,
    describe_unset,
)
from app.services.health_service import CheckResult, CheckStatus, HealthService

logger = logging.getLogger(__name__)

TRELLO_API_URL = "https://api.trello.com/1"

# How long a call to Trello may take, one that uploads a cover, and the
# readiness check's own call
REQUEST_TIMEOUT_SECONDS = 10.0
UPLOAD_TIMEOUT_SECONDS = 60.0
CHECK_TIMEOUT_SECONDS = 2.0


@dataclass(frozen=True)
class Cover:
    """A card's cover: the picture's file, as Trello stores it."""

    name: str
    data: bytes
    mime_type: str


class _TrelloList(BaseModel):
    id: str
    name: str


class _TrelloCard(BaseModel):
    url: str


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
        lists = self._open_lists("read the board's lists")
        return [trello_list.name for trello_list in lists]

    def list_id(self, operation: str, name: str) -> str:
        """The id of the board's open list named name, its first by the board's order.

        Raises:
            NotConfiguredException: If the key, the token or the board is not set
            InvalidOperationException: If the board has no open list of the name
            ExternalServiceException: If Trello cannot be reached or refuses
        """
        for trello_list in self._open_lists(operation):
            if trello_list.name == name:
                return trello_list.id
        raise InvalidOperationException(
            operation, f"the board has no open list named {name!r}"
        )

    def make_card(
        self, list_id: str, name: str, description: str, cover: Cover | None
    ) -> str:
        """Make a card on the list, with its cover; answers the card's link.

        One call makes the card and uploads its cover, which Trello makes the
        card's cover as the card's first picture: a card is made whole or not
        at all.

        Raises:
            NotConfiguredException: If the key, the token or the board is not set
            ExternalServiceException: If Trello cannot be reached or refuses
        """
        operation = "make the card"
        self._require_settings(operation)
        response = self._call(
            operation,
            "POST",
            "/cards",
            UPLOAD_TIMEOUT_SECONDS,
            data={"idList": list_id, "name": name, "desc": description},
            files=(
                None
                if cover is None
                else {"fileSource": (cover.name, cover.data, cover.mime_type)}
            ),
        )
        try:
            card = _TrelloCard.model_validate_json(response.content)
        except ValidationError as exc:
            raise ExternalServiceException(
                operation, f"Trello answered something other than a card: {exc}"
            ) from exc
        return card.url

    def check_readiness(self) -> CheckResult:
        """Readiness check: Trello answers for the board."""
        missing = self.missing_settings()
        if missing:
            return CheckResult(CheckStatus.DISABLED, describe_unset(missing))
        self._call(
            "reach the board",
            "GET",
            f"/boards/{self.board_id}",
            CHECK_TIMEOUT_SECONDS,
            params={"fields": "id"},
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

    def _open_lists(self, operation: str) -> list[_TrelloList]:
        """The board's open lists, in the board's order."""
        self._require_settings(operation)
        response = self._call(
            operation,
            "GET",
            f"/boards/{self.board_id}/lists",
            REQUEST_TIMEOUT_SECONDS,
            params={"filter": "open", "fields": "name"},
        )
        try:
            return _TRELLO_LISTS.validate_json(response.content)
        except ValidationError as exc:
            raise ExternalServiceException(
                operation, f"Trello answered something other than lists: {exc}"
            ) from exc

    def _call(
        self, operation: str, method: str, path: str, timeout: float, **request: Any
    ) -> httpx.Response:
        """Call Trello, raising ExternalServiceException unless it answers 200.

        request is httpx's: the call's params, data or files.
        """
        authorization = (
            f'OAuth oauth_consumer_key="{self.api_key}", oauth_token="{self.token}"'
        )
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.request(
                    method,
                    f"{TRELLO_API_URL}{path}",
                    headers={"Authorization": authorization},
                    **request,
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
