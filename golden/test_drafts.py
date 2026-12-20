"""The golden check: each golden page and paper recipe drafted as a client drafts it, against its card.

Every page in the golden folder is sent to the draft route, gzipped, with its
canonical link, by a holder of the user role, and its task is read at the task
status route until it ends. The draft is compared with the page's kept card by
field (``comparison.py``), a page not in Dutch with the grader's verdicts on its
lines (``grader.py``), and its list is one of the test board's. A page
without its kept card fails. Run with ``GOLDEN_WRITE_MISSING_CARDS=1``, the
check first writes such a page's card beside it from the draft, in the kept
cards' shape, for a person to read and keep; the page is checked on the next
run.

Every paper recipe (``paper.py``) is sent to the photo draft route the same
way, its photos in their order, each as the app sends a page, and its draft
compared with its kept card as a page's in the paper's language, but for its
picture, which is compared by its photo and its box's overlap. A paper recipe
without its kept card fails; its card is typed out from the photos by a person,
never written from a draft.

Run with ``GOLDEN_DRAFTS_DIR`` set to a folder, the check writes every draft
there, a page's and a paper recipe's, under its kept card's file name and in
the kept cards' shape, a paper card's ``Image:`` line its photo and its box,
for a person to read beside the kept card. Each is written before the draft is
compared, so that a draft that fails is written too.
"""

import base64
import gzip
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from app.app import App
from app.app_config import AppSettings
from app.services.recipe_card import RecipeParts
from comparison import (
    differences,
    in_dutch,
    photo_picture_differences,
    recipe_differences,
    translated_differences,
    translated_recipe_differences,
)
from grader import Grader
from kept_cards import (
    KeptCard,
    PhotoPicture,
    card_text,
    golden_page_paths,
    read_description,
)
from paper import PaperRecipe, as_sent, paper_recipes
from tasks import ended_task
from trello_board import Board

# It calls OpenAI: only golden-live runs it (pytest.ini)
pytestmark = pytest.mark.live

_WRITE_MISSING_CARDS = os.environ.get("GOLDEN_WRITE_MISSING_CARDS") == "1"
# The folder each draft is written to, for a person to read; None for none
_DRAFTS_DIR = os.environ.get("GOLDEN_DRAFTS_DIR") or None

# How long a draft may take
_DRAFT_DEADLINE_SECONDS = 600.0

_CANONICAL = re.compile(r"""<link\b[^>]*\brel=["']canonical["'][^>]*>""", re.I)
_HREF = re.compile(r"""\bhref=["']([^"']+)["']""", re.I)

# A key OpenAI knows nothing of
_WRONG_OPENAI_KEY = "sk-" + "0" * 48


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestDrafts:
    @pytest.mark.parametrize("page", golden_page_paths(), ids=lambda page: page.stem)
    def test_the_draft_is_the_pages_kept_card(
        self,
        page: Path,
        oidc_app: App,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
    ) -> None:
        card = page.with_suffix(".txt")
        if not card.exists() and not _WRITE_MISSING_CARDS:
            pytest.fail(
                f"{page.name} has no kept card, {card.name}. Run the check with "
                "GOLDEN_WRITE_MISSING_CARDS=1 to write one from a draft."
            )

        task = _draft(oidc_client, generate_test_jwt(roles=["user"]), page)

        assert task["status"] == "completed", task["error"]
        draft: dict[str, Any] = task["result"]
        drafted = read_description(draft["title"], draft["description"])
        if _DRAFTS_DIR:
            _write_card(Path(_DRAFTS_DIR) / card.name, draft, drafted, draft["picture"])
        if not card.exists():
            _write_card(card, draft, drafted, draft["picture"])
            pytest.fail(
                f"{page.name} had no kept card: {card} is written from this "
                "draft, to read and keep. The page is checked on the next run."
            )
        assert draft["list"] in board.open_list_names()
        kept = KeptCard.read(card)
        html = page.read_bytes().decode("utf-8")
        if in_dutch(html):
            found = differences(kept.parts, kept.picture, drafted, draft["picture"])
        else:
            grader = Grader(oidc_app.container.openai_service())
            found = translated_differences(
                kept.parts, kept.picture, drafted, draft["picture"], grader
            )
        assert not found, f"{page.stem}'s draft differs from its kept card:\n" + (
            "\n".join(str(difference) for difference in found)
        )


class TestPaperDrafts:
    @pytest.mark.parametrize("recipe", paper_recipes(), ids=lambda recipe: recipe.name)
    def test_the_draft_is_the_recipes_kept_card(
        self,
        recipe: PaperRecipe,
        oidc_app: App,
        oidc_client: FlaskClient,
        generate_test_jwt: Callable[..., str],
        board: Board,
    ) -> None:
        assert recipe.photos, f"{recipe.name} has a kept card and no photos"
        assert len(recipe.cards) == 1, (
            f"{recipe.name} has {len(recipe.cards)} kept cards, not one: "
            f"{[card.name for card in recipe.cards]}. Type its card out from its "
            "photos as NAME.LANG.txt, LANG the paper's language."
        )
        card = recipe.cards[0]

        task = _draft_from_photos(
            oidc_client, generate_test_jwt(roles=["user"]), recipe.photos
        )

        assert task["status"] == "completed", task["error"]
        draft: dict[str, Any] = task["result"]
        drafted = read_description(draft["title"], draft["description"])
        picture = (
            None
            if draft["picture"] is None
            else PhotoPicture(
                photo=draft["picture"]["photo"], **draft["picture"]["box"]
            )
        )
        if _DRAFTS_DIR:
            _write_card(
                Path(_DRAFTS_DIR) / card.name,
                draft,
                drafted,
                None if picture is None else picture.line(),
            )
        assert draft["list"] in board.open_list_names()
        kept = KeptCard.read(card)
        if recipe.language(card) == "nl":
            found = recipe_differences(kept.parts, drafted)
        else:
            grader = Grader(oidc_app.container.openai_service())
            found = translated_recipe_differences(kept.parts, drafted, grader)
        found.extend(
            photo_picture_differences(PhotoPicture.read(kept.picture), picture)
        )
        assert not found, f"{recipe.name}'s draft differs from its kept card:\n" + (
            "\n".join(str(difference) for difference in found)
        )


class TestDraftWithAWrongOpenAIKey:
    @pytest.fixture
    def test_app_settings(self, test_app_settings: AppSettings) -> AppSettings:
        return test_app_settings.model_copy(
            update={"openai_api_key": _WRONG_OPENAI_KEY}
        )

    def test_the_task_fails_saying_openai_refused(
        self, oidc_client: FlaskClient, generate_test_jwt: Callable[..., str]
    ) -> None:
        task = _draft(
            oidc_client, generate_test_jwt(roles=["user"]), golden_page_paths()[0]
        )

        assert task["status"] == "failed"
        assert task["result"] is None
        assert task["error"].startswith(
            "Cannot write the draft because external service failed: "
            "OpenAI answered 401"
        )


def _write_card(
    path: Path, draft: dict[str, Any], drafted: RecipeParts, picture: str | None
) -> None:
    """The draft written to path in the kept cards' shape, its description as drafted."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = card_text(draft["title"], drafted.servings, picture, draft["description"])
    path.write_bytes(text.encode("utf-8"))


def _draft(client: FlaskClient, token: str, page: Path) -> dict[str, Any]:
    """The task that drafted the page, read until it ended."""
    html = page.read_bytes().decode("utf-8")
    canonical = _CANONICAL.search(html)
    href = _HREF.search(canonical[0]) if canonical else None
    assert href, f"{page.name} names no canonical link, the page's link"
    body = gzip.compress(json.dumps({"link": href[1], "html": html}).encode("utf-8"))

    started = client.post(
        "/api/drafts/page",
        data=body,
        headers={
            **_bearer(token),
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
        },
    )

    assert started.status_code == 202, started.get_data(as_text=True)
    return ended_task(
        client, token, (started.json or {})["task_id"], _DRAFT_DEADLINE_SECONDS
    )


def _draft_from_photos(
    client: FlaskClient, token: str, photos: list[Path]
) -> dict[str, Any]:
    """The task that drafted the paper recipe of the photos, read until it ended."""
    sent = [base64.b64encode(as_sent(photo)).decode("ascii") for photo in photos]

    started = client.post(
        "/api/drafts/photos", json={"photos": sent}, headers=_bearer(token)
    )

    assert started.status_code == 202, started.get_data(as_text=True)
    return ended_task(
        client, token, (started.json or {})["task_id"], _DRAFT_DEADLINE_SECONDS
    )
