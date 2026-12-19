"""The golden suite: the backend against the real OpenAI and Trello, and the kept cards.

It runs as ``kc project test --project golden``, and with every
``kc project test`` from the repo's root; never in CI, whose suite runner runs
the backend's own suite alone, and never in that suite, which collects
``backend/tests`` only. It runs on the backend's environment
(``uv run --project ../backend``) and builds the backend's app on the
template's fixtures, which it loads from the backend's tests.

The keys are the environment's ``OPENAI_API_KEY_SECRET``,
``TRELLO_API_KEY_SECRET`` and ``TRELLO_TOKEN_SECRET``, which
RecipeImportServer's ``.kubecoder/config.yaml`` gives; the suite hands them to
the app it builds, and no other suite reads them. The board is
``Recepten - TEST``, found by its name among the boards the token reaches, and
the tests touch no other: a test that needs more lists than it has makes them
there. The kept cards and the paper recipes are the spec repo's, checked out
beside this repo (``kept_cards.py``, ``paper.py``). Without a key, the test
board, the kept cards or the paper recipes, or with a key OpenAI refuses, the
run stops before its first test, saying what to do.
"""

import os

import httpx
import openai
import pytest

from app.app_config import AppSettings
from kept_cards import GOLDEN_FOLDER, kept_card_paths
from paper import PAPER_FOLDER, paper_recipes
from trello_board import TEST_BOARD_NAME, Board

# The template's fixtures, the app and its clients; a fixture here replaces
# one of theirs of the same name
pytest_plugins = ["tests.conftest_infrastructure"]

_BOARD = pytest.StashKey[Board]()
_OPENAI_API_KEY = pytest.StashKey[str]()


def pytest_sessionstart(session: pytest.Session) -> None:
    """Stop the run before the first test without a key, the board or the cards."""
    if not kept_card_paths():
        pytest.exit(
            f"{GOLDEN_FOLDER} holds no kept card. Check RecipeImportServerSpecs out "
            "beside RecipeImportServer, its golden pages and their cards in its "
            "golden/ folder.",
            returncode=1,
        )
    if not paper_recipes():
        pytest.exit(
            f"{PAPER_FOLDER} holds no paper recipe. Check RecipeImportServerSpecs "
            "out beside RecipeImportServer, the paper recipes' photos and their "
            "cards in its golden/paper/ folder.",
            returncode=1,
        )

    openai_api_key = os.environ.get("OPENAI_API_KEY_SECRET")
    api_key = os.environ.get("TRELLO_API_KEY_SECRET")
    token = os.environ.get("TRELLO_TOKEN_SECRET")
    if not openai_api_key or not api_key or not token:
        pytest.exit(
            "OPENAI_API_KEY_SECRET, TRELLO_API_KEY_SECRET and TRELLO_TOKEN_SECRET "
            "must all be set. RecipeImportServer's .kubecoder/config.yaml gives "
            "them under secrets: run the suite in an environment started from "
            "that config (kc env restart applies a changed one).",
            returncode=1,
        )

    settings = AppSettings()
    with openai.OpenAI(api_key=openai_api_key, timeout=10.0, max_retries=0) as client:
        for model in (settings.openai_model, settings.openai_photos_model):
            try:
                client.models.retrieve(model)
            except openai.APIError as exc:
                pytest.exit(
                    f"OpenAI cannot be reached, or refuses OPENAI_API_KEY_SECRET "
                    f"for the model {model}: {exc}. Check that api.openai.com "
                    "answers from here, and that the key is the one the "
                    "environment's openai-api-key secret holds.",
                    returncode=1,
                )
    session.config.stash[_OPENAI_API_KEY] = openai_api_key

    try:
        boards = Board.find(TEST_BOARD_NAME, api_key, token)
    except httpx.HTTPError as exc:
        pytest.exit(
            f"Trello cannot be reached, or refuses TRELLO_TOKEN_SECRET: {exc}. "
            "Check that api.trello.com answers from here, and that the token is "
            "the one the environment's trello-token secret holds.",
            returncode=1,
        )
    if len(boards) != 1:
        pytest.exit(
            f"The Trello token reaches {len(boards)} open boards named "
            f"{TEST_BOARD_NAME!r}; the suite needs exactly one. Make the board, "
            "in a workspace the token's member belongs to, or archive the extra "
            "one.",
            returncode=1,
        )
    session.config.stash[_BOARD] = boards[0]


@pytest.fixture
def board(request: pytest.FixtureRequest) -> Board:
    """The test board, as the run's start found it."""
    return request.config.stash[_BOARD]


@pytest.fixture
def openai_api_key(request: pytest.FixtureRequest) -> str:
    """The environment's OpenAI key, as the run's start found it."""
    return request.config.stash[_OPENAI_API_KEY]


@pytest.fixture
def test_app_settings(board: Board, openai_api_key: str) -> AppSettings:
    """App settings with the environment's keys, on the test board."""
    return AppSettings(
        trello_api_key=board.api_key,
        trello_token=board.token,
        trello_board_id=board.id,
        openai_api_key=openai_api_key,
    )
