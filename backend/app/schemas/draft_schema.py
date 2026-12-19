"""Schemas of a recipe card's draft."""

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, HttpUrl


class DraftFromPageRequestSchema(BaseModel):
    """A recipe page to draft a card from, as the client holds it.

    Sent as JSON, gzipped, with ``Content-Encoding: gzip``.
    """

    link: HttpUrl = Field(
        ...,
        description="The page's link, absolute",
        json_schema_extra={"example": "https://www.example.com/recepten/soep"},
    )
    html: str = Field(
        ...,
        min_length=1,
        description="The page's HTML, whole, as the client's browser rendered it",
    )


class DraftFromPhotosRequestSchema(BaseModel):
    """A paper recipe's photos to draft a card from, as the client took them.

    A refusal holds none of the input, so that no answer or log line holds a
    photo.
    """

    model_config = ConfigDict(hide_input_in_errors=True)

    photos: list[Base64Bytes] = Field(
        ...,
        min_length=1,
        description=(
            "The recipe's pages, one or more, in the order they were taken, each "
            "a JPEG in base64"
        ),
    )


class _Draft(BaseModel):
    """A draft of a recipe's card, as the review shows it, but for its picture."""

    title: str = Field(
        ...,
        description="The recipe's title, the card's name",
        json_schema_extra={"example": "Appel- en bramencrumble"},
    )
    description: str = Field(
        ...,
        description="The card's description, in Markdown, in the recipe book's format",
    )
    list: str = Field(
        ...,
        description="The name of the board's list the model picked",
        json_schema_extra={"example": "Nagerechten"},
    )


class DraftSchema(_Draft):
    """A draft of a recipe page's card, as the review shows it."""

    picture: str | None = Field(
        ...,
        description=(
            "The absolute link of the recipe's own picture; null where the page "
            "has no picture of the dish"
        ),
    )


class PhotoBoxSchema(BaseModel):
    """A box on a photo, in the photo's pixels as sent, from its top left corner.

    It lies inside the photo and holds at least one pixel each way.
    """

    left: int = Field(..., ge=0, description="The box's left edge")
    top: int = Field(..., ge=0, description="The box's top edge")
    right: int = Field(..., ge=1, description="The box's right edge, past its pixels")
    bottom: int = Field(..., ge=1, description="The box's bottom edge, past its pixels")


class PhotoPictureSchema(BaseModel):
    """The dish's picture on one of the photos sent."""

    photo: int = Field(
        ...,
        ge=0,
        description="The photo's place among those sent, counting from 0",
    )
    box: PhotoBoxSchema = Field(..., description="The box around the picture")


class DraftFromPhotosSchema(_Draft):
    """A draft of a paper recipe's card, from its photos, as the review shows it."""

    picture: PhotoPictureSchema | None = Field(
        ...,
        description=(
            "The dish's picture on one of the photos; null where no photo shows "
            "the dish"
        ),
    )
