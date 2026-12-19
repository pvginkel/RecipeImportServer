"""Making a recipe's card on the board, as a client reviewed it.

The card goes on the board's list the client names, the title its name and
the description as sent. Its cover is the picture: downloaded from its link,
a WebP re-encoded to JPEG and anything else uploaded as it came, or the JPEG
the client sends. Whether a downloaded picture is WebP is read from what its
host sends, not from its link: a host may answer a ``.jpg`` link with WebP to
a client that accepts it, as the download does.
"""

import io
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageFile
from pydantic import BaseModel

from app.core_exceptions import ExternalServiceException
from app.exceptions import ValidationException
from app.schemas.card_schema import MadeCardSchema
from app.schemas.task_schema import TaskStartResponse
from app.services.base_task import BaseTask, ProgressHandle
from app.services.task_service import TaskService
from app.services.trello_service import Cover, TrelloService

_OPERATION = "make the card"

# The pictures a card shows as its cover, and WebP, which is re-encoded
PICTURE_ACCEPT = "image/jpeg, image/png, image/gif, image/webp"

# The most a downloaded picture may hold, and how long its download may take
MAX_PICTURE_BYTES = 20 * 1024 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 30.0

# The quality a WebP is re-encoded to JPEG at
JPEG_QUALITY = 90

# Pillow reads a JPEG that holds further pictures, as some cameras write, as MPO
_JPEG_FORMATS = ("JPEG", "MPO")

# What Pillow raises on data that is no picture it reads whole: ValueError
# on a PNG whose header chunk is cut short
_UNREADABLE = (OSError, ValueError, Image.DecompressionBombError)

_JPEG_SENT_NAME = "picture.jpg"


class MakeCardTask(BaseTask):
    """Makes a reviewed card; its result is a ``MadeCardSchema``."""

    def __init__(self, card_service: "CardService") -> None:
        super().__init__()
        self.card_service = card_service

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        return self.card_service.make_card(
            kwargs["list_id"],
            kwargs["title"],
            kwargs["description"],
            kwargs["picture_link"],
            kwargs["picture_jpeg"],
        )


class CardService:
    """Makes reviewed recipe cards on the board, as tasks."""

    def __init__(
        self, trello_service: TrelloService, task_service: TaskService
    ) -> None:
        self.trello_service = trello_service
        self.task_service = task_service

    def start_make_card(
        self,
        title: str,
        description: str,
        list_name: str,
        picture_link: str | None,
        picture_jpeg: bytes | None,
        caller_subject: str | None,
    ) -> TaskStartResponse:
        """Start the task that makes the card, on the board's list named list_name.

        Its cover is the picture at picture_link, or picture_jpeg; neither
        makes a card without a cover.

        Raises:
            ValidationException: If picture_jpeg is not a JPEG
            NotConfiguredException: If Trello's key, token or board is not set
            InvalidOperationException: If the board has no open list of the name
            ExternalServiceException: If Trello cannot be reached or refuses
        """
        if picture_jpeg is not None:
            _require_jpeg(picture_jpeg)
        list_id = self.trello_service.list_id(_OPERATION, list_name)
        return self.task_service.start_task(
            MakeCardTask(self),
            caller_subject=caller_subject,
            list_id=list_id,
            title=title,
            description=description,
            picture_link=picture_link,
            picture_jpeg=picture_jpeg,
        )

    def make_card(
        self,
        list_id: str,
        title: str,
        description: str,
        picture_link: str | None,
        picture_jpeg: bytes | None,
    ) -> MadeCardSchema:
        """Make the card on the list; a picture that does not download makes none.

        Raises:
            ExternalServiceException: If the picture does not download or is no
                picture, or Trello cannot be reached or refuses
        """
        if picture_link is not None:
            cover: Cover | None = cover_of(download_picture(picture_link), picture_link)
        elif picture_jpeg is not None:
            cover = Cover(
                name=_JPEG_SENT_NAME, data=picture_jpeg, mime_type="image/jpeg"
            )
        else:
            cover = None
        link = self.trello_service.make_card(list_id, title, description, cover)
        return MadeCardSchema(link=link)


def download_picture(link: str) -> bytes:
    """The picture at link, as its host sends it.

    Raises:
        ExternalServiceException: If the link cannot be reached, answers other
            than 200, or holds more than MAX_PICTURE_BYTES
    """
    try:
        with (
            httpx.Client(
                timeout=DOWNLOAD_TIMEOUT_SECONDS, follow_redirects=True
            ) as client,
            client.stream("GET", link, headers={"Accept": PICTURE_ACCEPT}) as response,
        ):
            if response.status_code != 200:
                raise ExternalServiceException(
                    _OPERATION, f"the picture at {link} answered {response.status_code}"
                )
            return read_capped(response.iter_bytes(), link)
    except httpx.HTTPError as exc:
        raise ExternalServiceException(
            _OPERATION, f"the picture at {link} could not be downloaded: {exc}"
        ) from exc


def read_capped(chunks: Iterable[bytes], link: str) -> bytes:
    """The chunks of the picture at link, joined.

    Raises:
        ExternalServiceException: If they hold more than MAX_PICTURE_BYTES
    """
    data = bytearray()
    for chunk in chunks:
        data += chunk
        if len(data) > MAX_PICTURE_BYTES:
            raise ExternalServiceException(
                _OPERATION,
                f"the picture at {link} holds more than "
                f"{MAX_PICTURE_BYTES // (1024 * 1024)} MiB",
            )
    return bytes(data)


def cover_of(data: bytes, link: str) -> Cover:
    """The cover of the picture downloaded from link: a WebP re-encoded to JPEG.

    The cover is named as the link's last part, a re-encoded one's ending in
    ``.jpg``.

    Raises:
        ExternalServiceException: If data is no picture, or one without a MIME type
    """
    try:
        picture = _read_whole(data)
    except _UNREADABLE as exc:
        raise ExternalServiceException(
            _OPERATION, f"the picture at {link} is no picture: {exc}"
        ) from exc
    name = PurePosixPath(urlsplit(link).path).name or "picture"
    if picture.format == "WEBP":
        jpeg = io.BytesIO()
        picture.convert("RGB").save(jpeg, "JPEG", quality=JPEG_QUALITY)
        return Cover(
            name=str(PurePosixPath(name).with_suffix(".jpg")),
            data=jpeg.getvalue(),
            mime_type="image/jpeg",
        )
    if picture.format in _JPEG_FORMATS:
        return Cover(name=name, data=data, mime_type="image/jpeg")
    mime_type = picture.get_format_mimetype()
    if mime_type is None:
        raise ExternalServiceException(
            _OPERATION,
            f"the picture at {link} is a {picture.format} file, which has no MIME type",
        )
    return Cover(name=name, data=data, mime_type=mime_type)


def _require_jpeg(data: bytes) -> None:
    """Raise ValidationException unless data is a whole JPEG."""
    try:
        picture = _read_whole(data)
    except _UNREADABLE as exc:
        raise ValidationException(f"The picture sent is not a JPEG: {exc}") from exc
    if picture.format not in _JPEG_FORMATS:
        raise ValidationException(
            f"The picture sent is not a JPEG: it is a {picture.format} file"
        )


def _read_whole(data: bytes) -> ImageFile.ImageFile:
    """The picture data holds, decoded whole, so that one cut short fails."""
    picture = Image.open(io.BytesIO(data))
    picture.load()
    return picture
