"""The recipe cards a client makes on the board."""

import warnings
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify, request
from spectree import Response as SpectreeResponse

from app.schemas.card_schema import MakeCardRequestSchema
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.task_schema import TaskStartResponse
from app.services.card_service import CardService
from app.services.container import ServiceContainer
from app.utils.auth import get_auth_context
from app.utils.spectree_config import api

cards_bp = Blueprint("cards", __name__, url_prefix="/cards")


# json= documents the body, which the handler validates itself: SpecTree's own
# answer to an invalid one holds the JPEG it was sent, and is not the error
# envelope. Skipping its validation, SpecTree warns that it fills no json
# argument from the handler's annotations; the handler takes none.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)
    _validate_make_card = api.validate(
        json=MakeCardRequestSchema,
        resp=SpectreeResponse(
            HTTP_202=TaskStartResponse,
            HTTP_400=ApiErrorResponseSchema,
            HTTP_409=ApiErrorResponseSchema,
            HTTP_413=ApiErrorResponseSchema,
            HTTP_502=ApiErrorResponseSchema,
            HTTP_503=ApiErrorResponseSchema,
        ),
        skip_validation=True,
    )


@cards_bp.route("", methods=["POST"])
@_validate_make_card
@inject
def make_card(
    card_service: CardService = Provide[ServiceContainer.card_service],
) -> Any:
    """Make the card a client reviewed on the board, which a task does.

    The card goes on the board's open list ``list`` names, with ``title`` as
    its name and ``description`` as its description, as sent. Its cover is
    the picture at ``picture_link``, which the service downloads, or the JPEG
    in ``picture_jpeg``; a WebP downloaded is re-encoded to JPEG, anything
    else uploaded as it came. Without either, the card has no cover. The
    answer is 202 at once, with the task making the card.

    The card's link is the task's result, read at
    ``GET /api/tasks/{task_id}/status`` until the task has ended: ``link``. A
    failed task's ``error`` says why, such as the picture not downloading or
    Trello refusing the call; it made no card.

    Answers 400 to a body that is not the JSON object below, that gives both a
    picture's link and a JPEG, or whose JPEG is not one; 409 to a list name
    that is none of the board's open lists, and no card is made; 413 to a body
    larger than the service takes; 502 when Trello cannot be reached or
    refuses; and 503 with code ``NOT_CONFIGURED`` when the service lacks
    Trello's key, token or board, its message naming which.
    """
    card = MakeCardRequestSchema.model_validate_json(request.get_data())
    auth = get_auth_context()
    started = card_service.start_make_card(
        card.title,
        card.description,
        card.list,
        None if card.picture_link is None else str(card.picture_link),
        card.picture_jpeg,
        auth.subject if auth else None,
    )
    return jsonify(started.model_dump(mode="json")), 202
