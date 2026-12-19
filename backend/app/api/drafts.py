"""Drafts of a recipe's card, which the model writes."""

import warnings
import zlib
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify, request
from spectree import Response as SpectreeResponse

from app.exceptions import PayloadTooLargeException, ValidationException
from app.schemas.common import ApiErrorResponseSchema
from app.schemas.draft_schema import (
    DraftFromPageRequestSchema,
    DraftFromPhotosRequestSchema,
)
from app.schemas.task_schema import TaskStartResponse
from app.services.container import ServiceContainer
from app.services.draft_service import DraftService
from app.utils.auth import get_auth_context
from app.utils.spectree_config import api

# The most a page's body may hold unzipped, in bytes
MAX_PAGE_BYTES = 10 * 1024 * 1024

drafts_bp = Blueprint("drafts", __name__, url_prefix="/drafts")


# json= documents the body, which the handler reads and validates itself:
# SpecTree cannot read a gzipped one. Skipping its validation, SpecTree warns
# that it fills no json argument from the handler's annotations; the handler
# takes none.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)
    _validate_draft_from_page = api.validate(
        json=DraftFromPageRequestSchema,
        resp=SpectreeResponse(
            HTTP_202=TaskStartResponse,
            HTTP_400=ApiErrorResponseSchema,
            HTTP_413=ApiErrorResponseSchema,
            HTTP_503=ApiErrorResponseSchema,
        ),
        skip_validation=True,
    )


@drafts_bp.route("/page", methods=["POST"])
@_validate_draft_from_page
@inject
def draft_from_page(
    draft_service: DraftService = Provide[ServiceContainer.draft_service],
) -> Any:
    """Ask for the draft of a recipe page's card, which a task writes.

    The body is the JSON object below, gzipped, sent with
    ``Content-Encoding: gzip``: the page's link and its HTML as the client's
    browser rendered it, whole; the service strips it. Unzipped, it holds at
    most 10 MiB. The answer is 202 at once, with the task writing the draft.

    The draft is the task's result, read at ``GET /api/tasks/{task_id}/status``
    until the task has ended: ``title``, the recipe's title and the card's
    name; ``description``, the card's description in Markdown, in the recipe
    book's format; ``list``, the name of the board's list the model picked;
    and ``picture``, the absolute link of the recipe's own picture, or null
    where the page has no picture of the dish. A failed task's ``error`` says
    why, such as OpenAI or Trello refusing the call or not being reached.

    Answers 400 to a body that is not gzip, or whose JSON lacks the link or
    the HTML; 413 to one larger than 10 MiB unzipped; and 503 with code
    ``NOT_CONFIGURED`` when the service lacks OpenAI's key or Trello's key,
    token or board, its message naming which.
    """
    page = DraftFromPageRequestSchema.model_validate_json(_unzipped_body())
    auth = get_auth_context()
    started = draft_service.start_draft_from_page(
        str(page.link), page.html, auth.subject if auth else None
    )
    return jsonify(started.model_dump(mode="json")), 202


# json= documents the body, which the handler validates itself: SpecTree's own
# answer to an invalid one holds the photos it was sent, and is not the error
# envelope. Skipping its validation, SpecTree warns that it fills no json
# argument from the handler's annotations; the handler takes none.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)
    _validate_draft_from_photos = api.validate(
        json=DraftFromPhotosRequestSchema,
        resp=SpectreeResponse(
            HTTP_202=TaskStartResponse,
            HTTP_400=ApiErrorResponseSchema,
            HTTP_413=ApiErrorResponseSchema,
            HTTP_503=ApiErrorResponseSchema,
        ),
        skip_validation=True,
    )


@drafts_bp.route("/photos", methods=["POST"])
@_validate_draft_from_photos
@inject
def draft_from_photos(
    draft_service: DraftService = Provide[ServiceContainer.draft_service],
) -> Any:
    """Ask for the draft of a paper recipe's card from photos of its pages, which a task writes.

    The body is the JSON object below: ``photos``, the recipe's pages, one or
    more, in the order they were taken, each a JPEG in base64. The model reads
    them all in one call. The service reads each photo as it is sent and never
    turns it, whatever its orientation tag says; it keeps none once the task
    has run. The answer is 202 at once, with the task writing the draft.

    The draft is the task's result, read at ``GET /api/tasks/{task_id}/status``
    until the task has ended: ``title``, the recipe's title and the card's
    name; ``description``, the card's description in Markdown, in the recipe
    book's format; ``list``, the name of the board's list the model picked;
    and ``picture``, the dish's picture on one of the photos, or null where no
    photo shows the dish. A picture is ``photo``, that photo's place among
    those sent, counting from 0, and ``box``, the box around the picture in
    that photo's pixels as sent, from its top left corner: ``left``, ``top``,
    ``right`` and ``bottom``, the right and bottom edges past its pixels. The
    box lies inside the photo and holds at least one pixel each way. A failed
    task's ``error`` says why, such as OpenAI or Trello refusing the call or
    not being reached, or the model answering no draft.

    Answers 400 to a body that is not the JSON object below, that holds no
    photo, or one of whose photos is not a whole JPEG; 413 to a body larger
    than the service takes; and 503 with code ``NOT_CONFIGURED`` when the
    service lacks OpenAI's key or Trello's key, token or board, its message
    naming which. No answer holds a photo sent.
    """
    sent = DraftFromPhotosRequestSchema.model_validate_json(request.get_data())
    auth = get_auth_context()
    started = draft_service.start_draft_from_photos(
        sent.photos, auth.subject if auth else None
    )
    return jsonify(started.model_dump(mode="json")), 202


def _unzipped_body() -> bytes:
    """The request's body, unzipped.

    Raises:
        ValidationException: If the body is not one whole gzip stream
        PayloadTooLargeException: If it holds more than MAX_PAGE_BYTES unzipped
    """
    if request.content_encoding != "gzip":
        raise ValidationException(
            "The body must be gzipped, and sent with Content-Encoding: gzip"
        )
    decompressor = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
    try:
        body = decompressor.decompress(request.get_data(), MAX_PAGE_BYTES + 1)
    except zlib.error as exc:
        raise ValidationException(f"The body is not gzip: {exc}") from exc
    if len(body) > MAX_PAGE_BYTES:
        raise PayloadTooLargeException(
            f"The body holds more than {MAX_PAGE_BYTES // (1024 * 1024)} MiB unzipped"
        )
    if not decompressor.eof or decompressor.unused_data:
        raise ValidationException("The body is not one whole gzip stream")
    return body
