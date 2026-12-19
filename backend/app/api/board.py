"""The recipe board the cards go on."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify
from spectree import Response as SpectreeResponse

from app.schemas.board_schema import BoardListsResponseSchema
from app.schemas.common import ApiErrorResponseSchema
from app.services.container import ServiceContainer
from app.services.trello_service import TrelloService
from app.utils.spectree_config import api

board_bp = Blueprint("board", __name__, url_prefix="/board")


@board_bp.route("/lists", methods=["GET"])
@api.validate(
    resp=SpectreeResponse(
        HTTP_200=BoardListsResponseSchema,
        HTTP_502=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    ),
)
@inject
def get_board_lists(
    trello_service: TrelloService = Provide[ServiceContainer.trello_service],
) -> Any:
    """The names of the board's open lists, in the board's order.

    The lists a card can go on, read from Trello. Answers 503 with code
    ``NOT_CONFIGURED`` when the service lacks Trello's key, token or board,
    its message naming which, and 502 when Trello cannot be reached or refuses.
    """
    response = BoardListsResponseSchema(lists=trello_service.board_lists())
    return jsonify(response.model_dump(mode="json"))
