"""The golden suite's own reach into Trello: the test board, found by its name.

The tests read the board through it to know what the service should answer,
give the board the lists a test needs, read back the cards the service made,
and delete them. It touches no board but the one it finds.
"""

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

TRELLO_API_URL = "https://api.trello.com/1"

# The board the tests make their lists and cards on, and the only one they touch
TEST_BOARD_NAME = "Recepten - TEST"


@dataclass(frozen=True)
class TrelloList:
    id: str
    name: str
    closed: bool
    pos: float


@dataclass(frozen=True)
class Attachment:
    name: str
    mime_type: str
    data: bytes


@dataclass(frozen=True)
class TrelloCard:
    id: str
    name: str
    description: str
    list_id: str
    # How many attachments it has, and its cover, None for a card without one
    attachments: int
    cover: Attachment | None


class Board:
    """A Trello board, called as the member whose key and token are given."""

    def __init__(self, board_id: str, api_key: str, token: str) -> None:
        self.id = board_id
        self.api_key = api_key
        self.token = token

    @classmethod
    def find(cls, name: str, api_key: str, token: str) -> list["Board"]:
        """The open boards named name among those the token reaches.

        Those are the member's own boards and its workspaces' boards.

        Raises:
            httpx.HTTPError: If Trello cannot be reached or refuses the token
        """
        with _client(api_key, token) as client:
            boards = _get(client, "/members/me/boards", filter="open", fields="name")
            for organization in _get(client, "/members/me/organizations", fields="id"):
                boards += _get(
                    client,
                    f"/organizations/{organization['id']}/boards",
                    filter="open",
                    fields="name",
                )
        ids = {board["id"] for board in boards if board["name"] == name}
        return [cls(board_id, api_key, token) for board_id in sorted(ids)]

    def lists(self) -> list[TrelloList]:
        """Every list of the board, archived ones included, in the board's order."""
        with _client(self.api_key, self.token) as client:
            lists = _get(
                client,
                f"/boards/{self.id}/lists",
                filter="all",
                fields="name,closed,pos",
            )
        return sorted(
            (TrelloList(**trello_list) for trello_list in lists),
            key=lambda trello_list: trello_list.pos,
        )

    def open_list_names(self) -> list[str]:
        """The names of the board's open lists, in the board's order."""
        return [
            trello_list.name for trello_list in self.lists() if not trello_list.closed
        ]

    def list_id(self, name: str) -> str:
        """The id of the board's first open list of the name."""
        return next(
            trello_list.id
            for trello_list in self.lists()
            if trello_list.name == name and not trello_list.closed
        )

    def card(self, link: str) -> TrelloCard:
        """The card at link, its cover downloaded.

        Raises:
            ValueError: If the card is not on this board
        """
        # A card's link is https://trello.com/c/<short link>/<its name>
        short_link = urlsplit(link).path.split("/")[2]
        with _client(self.api_key, self.token) as client:
            card = _get_one(
                client,
                f"/cards/{short_link}",
                fields="name,desc,idList,idBoard,idAttachmentCover",
            )
            if card["idBoard"] != self.id:
                raise ValueError(f"The card at {link} is not on the test board")
            attachments = _get(
                client, f"/cards/{card['id']}/attachments", fields="name,mimeType,url"
            )
            cover = None
            for attachment in attachments:
                if attachment["id"] == card["idAttachmentCover"]:
                    download = client.get(attachment["url"])
                    download.raise_for_status()
                    cover = Attachment(
                        name=attachment["name"],
                        mime_type=attachment["mimeType"],
                        data=download.content,
                    )
        return TrelloCard(
            id=card["id"],
            name=card["name"],
            description=card["desc"],
            list_id=card["idList"],
            attachments=len(attachments),
            cover=cover,
        )

    def card_ids_named(self, name: str) -> list[str]:
        """The ids of the board's cards of the name, archived ones included."""
        with _client(self.api_key, self.token) as client:
            cards = _get(
                client, f"/boards/{self.id}/cards", filter="all", fields="name"
            )
        return [card["id"] for card in cards if card["name"] == name]

    def delete_card(self, card_id: str) -> None:
        """Delete the board's card of the id."""
        with _client(self.api_key, self.token) as client:
            card = _get_one(client, f"/cards/{card_id}", fields="idBoard")
            if card["idBoard"] != self.id:
                raise ValueError(f"The card {card_id} is not on the test board")
            client.delete(f"/cards/{card_id}").raise_for_status()

    def ensure_open_lists(self, names: list[str]) -> None:
        """Give the board an open list of each name, reopening or making one."""
        for name in names:
            self._ensure_list(name, closed=False)

    def ensure_archived_list(self, name: str) -> None:
        """Give the board an archived list of the name, archiving or making one."""
        self._ensure_list(name, closed=True)

    def _ensure_list(self, name: str, *, closed: bool) -> None:
        named = [
            trello_list for trello_list in self.lists() if trello_list.name == name
        ]
        if any(trello_list.closed == closed for trello_list in named):
            return
        with _client(self.api_key, self.token) as client:
            if named:
                list_id = named[0].id
            else:
                created = client.post(
                    "/lists", params={"idBoard": self.id, "name": name, "pos": "bottom"}
                )
                created.raise_for_status()
                list_id = created.json()["id"]
            if named or closed:
                client.put(
                    f"/lists/{list_id}/closed", params={"value": str(closed).lower()}
                ).raise_for_status()


def _client(api_key: str, token: str) -> httpx.Client:
    # In the Authorization header, the key and token stay out of every URL
    return httpx.Client(
        base_url=TRELLO_API_URL,
        timeout=10.0,
        headers={
            "Authorization": f'OAuth oauth_consumer_key="{api_key}", oauth_token="{token}"'
        },
    )


def _get(client: httpx.Client, path: str, **params: str) -> list[dict[str, Any]]:
    response = client.get(path, params=params)
    response.raise_for_status()
    result: list[dict[str, Any]] = response.json()
    return result


def _get_one(client: httpx.Client, path: str, **params: str) -> dict[str, Any]:
    response = client.get(path, params=params)
    response.raise_for_status()
    result: dict[str, Any] = response.json()
    return result
