"""Making a card, on the test board: each kind of picture, read back from Trello.

A card is made through the card route and its task, as a client makes it, by a
holder of the user role, from a kept card's title and description. It is read
back from Trello, its cover downloaded, and every card a test makes is deleted
at its end. The picture links come from the kept cards' ``Image:`` lines: one
whose host answers the service's download with a JPEG, and one whose host
answers it with a WebP, whatever its link's name.
"""

import base64
import io
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from PIL import Image

from app.services.card_service import download_picture
from app.services.recipe_card import write_description
from kept_cards import KeptCard, kept_card_paths
from tasks import ended_task
from trello_board import Board, TrelloCard

# How long making a card may take
_CARD_DEADLINE_SECONDS = 120.0

# The list the cards go on, and one the board has archived
_LIST = "Soep"
_ARCHIVED_LIST = "Archief"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _format(data: bytes) -> str | None:
    picture = Image.open(io.BytesIO(data))
    picture.load()
    return picture.format


@pytest.fixture(scope="module")
def pictures() -> dict[str, tuple[str, bytes]]:
    """A kept card's picture link of each format, by the format the service gets."""
    found: dict[str, tuple[str, bytes]] = {}
    for path in kept_card_paths():
        link = KeptCard.read(path).picture
        if link is not None:
            data = download_picture(link)
            found.setdefault(_format(data) or "", (link, data))
    return found


@pytest.fixture
def title() -> str:
    """The title of the test's cards, the test's own."""
    return f"Golden card {uuid.uuid4().hex[:12]}"


@pytest.fixture
def made(board: Board, title: str) -> Iterator[None]:
    """Delete, at the test's end, every card the test made, by its title."""
    yield
    for card_id in board.card_ids_named(title):
        board.delete_card(card_id)


@pytest.fixture
def card(board: Board, title: str) -> dict[str, Any]:
    """A card to make, the test's title on the first kept card's description."""
    board.ensure_open_lists([_LIST])
    kept = KeptCard.read(kept_card_paths()[0])
    return {
        "title": title,
        "description": write_description(kept.parts),
        "list": _LIST,
    }


@pytest.mark.usefixtures("made")
class TestMakingACard:
    def test_from_a_jpeg_link_its_cover_as_it_came(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
        card: dict[str, Any],
        pictures: dict[str, tuple[str, bytes]],
    ) -> None:
        link, jpeg = _picture(pictures, "JPEG")

        made = _make(oidc_client, generate_test_jwt, board, card, picture_link=link)

        assert made.cover is not None
        assert made.cover.mime_type == "image/jpeg"
        assert made.cover.data == jpeg

    def test_from_a_webp_link_its_cover_a_jpeg(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
        card: dict[str, Any],
        pictures: dict[str, tuple[str, bytes]],
    ) -> None:
        link, webp = _picture(pictures, "WEBP")

        made = _make(oidc_client, generate_test_jwt, board, card, picture_link=link)

        assert made.cover is not None
        assert made.cover.mime_type == "image/jpeg"
        assert made.cover.name.endswith(".jpg")
        cover = Image.open(io.BytesIO(made.cover.data))
        assert cover.format == "JPEG"
        assert cover.size == Image.open(io.BytesIO(webp)).size

    def test_from_a_jpeg_sent_its_cover_that_jpeg(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
        card: dict[str, Any],
    ) -> None:
        sent = io.BytesIO()
        Image.linear_gradient("L").convert("RGB").save(sent, "JPEG")
        jpeg = sent.getvalue()

        made = _make(
            oidc_client,
            generate_test_jwt,
            board,
            card,
            picture_jpeg=base64.b64encode(jpeg).decode("ascii"),
        )

        assert made.cover is not None
        assert made.cover.mime_type == "image/jpeg"
        assert made.cover.data == jpeg

    def test_without_a_picture_it_has_no_cover(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
        card: dict[str, Any],
    ) -> None:
        made = _make(oidc_client, generate_test_jwt, board, card)

        assert made.cover is None
        assert made.attachments == 0

    def test_a_picture_that_does_not_download_makes_no_card(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
        card: dict[str, Any],
        pictures: dict[str, tuple[str, bytes]],
    ) -> None:
        link, _ = _picture(pictures, "JPEG")
        folder, name = link.rsplit("/", 1)
        missing = f"{folder}/missing-{name}"
        token = generate_test_jwt(roles=["user"])

        task = _ended(oidc_client, token, {**card, "picture_link": missing})

        assert task["status"] == "failed"
        assert task["error"].startswith(
            "Cannot make the card because external service failed: the picture "
            f"at {missing} answered "
        )
        assert board.card_ids_named(card["title"]) == []

    @pytest.mark.parametrize(
        "list_name",
        [
            pytest.param(_ARCHIVED_LIST, id="archived"),
            pytest.param("Geen lijst van het bord", id="none of the board's"),
        ],
    )
    def test_a_list_not_on_the_board_is_refused_and_no_card_made(
        self,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
        card: dict[str, Any],
        list_name: str,
    ) -> None:
        board.ensure_archived_list(_ARCHIVED_LIST)
        assert list_name not in board.open_list_names()

        response = oidc_client.post(
            "/api/cards",
            json={**card, "list": list_name},
            headers=_bearer(generate_test_jwt(roles=["user"])),
        )

        assert response.status_code == 409
        json: dict[str, Any] = response.json or {}
        assert json["code"] == "INVALID_OPERATION"
        assert json["error"] == (
            f"Cannot make the card because the board has no open list named "
            f"{list_name!r}"
        )
        assert board.card_ids_named(card["title"]) == []


def _picture(pictures: dict[str, tuple[str, bytes]], fmt: str) -> tuple[str, bytes]:
    if fmt not in pictures:
        pytest.fail(
            f"No kept card's picture is a {fmt} as the service downloads it; the "
            f"kept cards' pictures are {sorted(pictures)}."
        )
    return pictures[fmt]


def _ended(client: FlaskClient, token: str, card: dict[str, Any]) -> dict[str, Any]:
    """The task that made the card, read until it ended."""
    started = client.post("/api/cards", json=card, headers=_bearer(token))

    assert started.status_code == 202, started.get_data(as_text=True)
    return ended_task(
        client, token, (started.json or {})["task_id"], _CARD_DEADLINE_SECONDS
    )


def _make(
    client: FlaskClient,
    generate_test_jwt: Callable[..., str],
    board: Board,
    card: dict[str, Any],
    **picture: str,
) -> TrelloCard:
    """The card made, read back from Trello: its name, description and list checked."""
    task = _ended(client, generate_test_jwt(roles=["user"]), {**card, **picture})

    assert task["status"] == "completed", task["error"]
    made = board.card(task["result"]["link"])
    assert made.name == card["title"]
    assert made.description == card["description"]
    assert made.list_id == board.list_id(_LIST)
    assert board.card_ids_named(card["title"]) == [made.id]
    return made
