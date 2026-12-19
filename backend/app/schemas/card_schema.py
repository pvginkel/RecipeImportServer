"""Schemas of a recipe's card, as a client makes it."""

from pydantic import (
    Base64Bytes,
    BaseModel,
    Field,
    HttpUrl,
    ValidationInfo,
    field_validator,
)


class MakeCardRequestSchema(BaseModel):
    """The card a client reviewed, to make on the board.

    Its cover is one of ``picture_link`` and ``picture_jpeg``; with neither,
    the card has no cover.
    """

    title: str = Field(
        ...,
        min_length=1,
        description="The card's name, the recipe's title",
        json_schema_extra={"example": "Appel- en bramencrumble"},
    )
    description: str = Field(
        ..., description="The card's description, in Markdown, as reviewed"
    )
    list: str = Field(
        ...,
        min_length=1,
        description="The name of the board's open list the card goes on",
        json_schema_extra={"example": "Nagerechten"},
    )
    picture_link: HttpUrl | None = Field(
        None,
        description=(
            "The link of the picture the service downloads as the card's cover; "
            "a WebP is re-encoded to JPEG, anything else uploaded as it came"
        ),
        json_schema_extra={"example": "https://www.example.com/recepten/soep.jpg"},
    )
    picture_jpeg: Base64Bytes | None = Field(
        None,
        description="The card's cover, a JPEG, in base64, such as a crop of a photo",
    )

    @field_validator("picture_jpeg")
    @classmethod
    def _not_with_a_link(
        cls, picture_jpeg: bytes | None, info: ValidationInfo
    ) -> bytes | None:
        if picture_jpeg is not None and info.data.get("picture_link") is not None:
            raise ValueError("A card's picture is a link or a JPEG, not both")
        return picture_jpeg


class MadeCardSchema(BaseModel):
    """A card made on the board."""

    link: str = Field(
        ...,
        description="The card's link on Trello",
        json_schema_extra={"example": "https://trello.com/c/AbCd1234/12-soep"},
    )
