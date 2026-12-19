"""Schemas of the recipe board."""

from pydantic import BaseModel, Field


class BoardListsResponseSchema(BaseModel):
    """The board's open lists, the lists a card can go on."""

    lists: list[str] = Field(
        ...,
        description="The names of the board's open lists, in the board's order",
        json_schema_extra={"example": ["Vis", "Pasta", "Soep"]},
    )
