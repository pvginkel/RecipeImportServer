"""The kept cards: each golden page's and paper recipe's card, read back into a recipe's parts.

The golden folder is the spec repo's, RecipeImportServerSpecs, checked out
beside this repo; the environment's ``GOLDEN_FOLDER`` points the suite at
another copy of it, such as a worktree of the spec repo. Each page there,
``NAME.html``, has its kept card beside it, ``NAME.txt``: a header naming the
title, the servings and the picture, a blank line, and the card's description,
which the template writes. The paper recipes are in its ``paper/``
(``paper.py``), each one's card in the same shape. The pages, the photos and
the cards are not this public repo's to hold.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from app.services.recipe_card import (
    IngredientGroup,
    RecipeParts,
    Tip,
    write_description,
)

GOLDEN_FOLDER = Path(
    os.environ.get("GOLDEN_FOLDER")
    or Path(__file__).resolve().parents[2] / "RecipeImportServerSpecs" / "golden"
)

_CARD = re.compile(
    r"Title: (?P<title>[^\n]*)\n"
    r"Persons: (?P<persons>[0-9]+)\n"
    r"Image: (?P<picture>[^\n]*)\n"
    r"\n"
    r"(?P<description>.*)\n",
    re.DOTALL,
)
_FIRST_LINE = re.compile(
    r"(?P<course>.+?) voor (?P<servings>[0-9]+) (?:persoon|personen)"
    r"(?: ca\. (?P<minutes>[0-9]+) min)?\."
)

_INGREDIENTS = "# Ingrediënten"
_STEPS = "# Bereiden"


@dataclass(frozen=True)
class KeptCard:
    """A card as the golden folder keeps it: its parts and its picture's link."""

    parts: RecipeParts
    # None for a card without a picture, its Image: line empty
    picture: str | None

    @classmethod
    def read(cls, path: Path) -> "KeptCard":
        """The card in path, read as written: its line ends are not converted."""
        text = path.read_bytes().decode("utf-8")
        card = _CARD.fullmatch(text)
        if card is None:
            raise ValueError(f"{path} is not a kept card: {text[:200]!r}")
        parts = read_description(card["title"], card["description"])
        if parts.servings != int(card["persons"]):
            raise ValueError(
                f"{path} has Persons: {card['persons']}, and its description "
                f"{parts.servings}"
            )
        return cls(parts=parts, picture=card["picture"] or None)

    def text(self) -> str:
        """The card in the kept cards' shape, its description the template's."""
        return (
            f"Title: {self.parts.title}\n"
            f"Persons: {self.parts.servings}\n"
            f"Image: {self.picture or ''}\n"
            "\n"
            f"{write_description(self.parts)}\n"
        )


@dataclass(frozen=True)
class PhotoPicture:
    """The dish's picture on a paper recipe's photo, as its card's ``Image:`` line names it.

    The photo's place among the recipe's, counting from 0, then the box's
    left, top, right and bottom, in that photo's pixels as the app sends it.
    """

    photo: int
    left: int
    top: int
    right: int
    bottom: int

    @classmethod
    def read(cls, line: str | None) -> "PhotoPicture | None":
        """The picture a paper card's ``Image:`` line names; None for an empty one.

        Raises:
            ValueError: If the line is not five whole numbers
        """
        if line is None:
            return None
        numbers = line.split(" ")
        if len(numbers) != 5 or not all(number.isdigit() for number in numbers):
            raise ValueError(f"Not a photo and a box: {line!r}")
        photo, left, top, right, bottom = (int(number) for number in numbers)
        return cls(photo=photo, left=left, top=top, right=right, bottom=bottom)


def kept_card_paths() -> list[Path]:
    """The golden folder's kept cards, by name."""
    return sorted(GOLDEN_FOLDER.glob("*.txt"))


def golden_page_paths() -> list[Path]:
    """The golden folder's pages, by name; each one's kept card has its stem."""
    return sorted(GOLDEN_FOLDER.glob("*.html"))


def read_description(title: str, description: str) -> RecipeParts:
    """The parts a description in today's format was written from.

    Raises:
        ValueError: If the description is not in today's format
    """
    first_line, heading, *blocks = description.split("\n\n")
    first = _FIRST_LINE.fullmatch(first_line)
    if first is None:
        raise ValueError(f"The first line is not today's: {first_line!r}")
    if heading != _INGREDIENTS:
        raise ValueError(f"{_INGREDIENTS!r} does not follow the first line")
    if _STEPS not in blocks:
        raise ValueError(f"The description has no {_STEPS!r}")

    at_steps = blocks.index(_STEPS)
    ingredients, groups = _read_ingredients(blocks[:at_steps])
    steps, tips = _read_steps(blocks[at_steps + 1 :])
    minutes = first["minutes"]
    return RecipeParts(
        title=title,
        course=first["course"],
        servings=int(first["servings"]),
        time_minutes=None if minutes is None else int(minutes),
        ingredients=ingredients,
        ingredient_groups=groups,
        steps=steps,
        tips=tips,
    )


def _read_ingredients(blocks: list[str]) -> tuple[list[str], list[IngredientGroup]]:
    """The ingredients under no heading, and the groups after them."""
    ingredients: list[str] = []
    groups: list[IngredientGroup] = []
    for block in blocks:
        if block.startswith("## "):
            groups.append(IngredientGroup(heading=block[3:], ingredients=[]))
        else:
            (groups[-1].ingredients if groups else ingredients).extend(
                _read_bullet(line) for line in block.split("\n")
            )
    return ingredients, groups


def _read_bullet(line: str) -> str:
    if not (line.startswith("* ") and line.endswith(".")):
        raise ValueError(f"Not an ingredient's bullet: {line!r}")
    return line[2:-1]


def _read_steps(blocks: list[str]) -> tuple[list[str], list[Tip]]:
    """The steps, and the tips after them."""
    steps: list[str] = []
    tips: list[Tip] = []
    for block in blocks:
        if block.startswith("# "):
            tips.append(Tip(heading=block[2:], paragraphs=[]))
        else:
            (tips[-1].paragraphs if tips else steps).append(block)
    return steps, tips
