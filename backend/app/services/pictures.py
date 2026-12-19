"""Pictures read whole, so that one cut short fails: a downloaded one, and a JPEG a client sends."""

import io

from PIL import Image, ImageFile

from app.exceptions import ValidationException

# Pillow reads a JPEG that holds further pictures, as some cameras write, as MPO
JPEG_FORMATS = ("JPEG", "MPO")

# What Pillow raises on data that is no picture it reads whole: ValueError
# on a PNG whose header chunk is cut short
UNREADABLE = (OSError, ValueError, Image.DecompressionBombError)


def read_whole(data: bytes) -> ImageFile.ImageFile:
    """The picture data holds, decoded whole, so that one cut short fails."""
    picture = Image.open(io.BytesIO(data))
    picture.load()
    return picture


def require_jpeg(data: bytes, name: str) -> ImageFile.ImageFile:
    """The JPEG data holds, decoded whole; name names it in the refusal.

    Raises:
        ValidationException: If data is not a whole JPEG
    """
    try:
        picture = read_whole(data)
    except UNREADABLE as exc:
        raise ValidationException(f"{name} is not a JPEG: {exc}") from exc
    if picture.format not in JPEG_FORMATS:
        raise ValidationException(
            f"{name} is not a JPEG: it is a {picture.format} file"
        )
    return picture
