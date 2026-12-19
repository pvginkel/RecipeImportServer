"""Schemas of a recipe card's draft."""

from pydantic import BaseModel, Field, HttpUrl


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


class DraftSchema(BaseModel):
    """A draft of a recipe's card, as the review shows it."""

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
    picture: str | None = Field(
        ...,
        description=(
            "The absolute link of the recipe's own picture; null where the page "
            "has no picture of the dish"
        ),
    )
