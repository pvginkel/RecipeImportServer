"""The kept cards: each golden page's and paper recipe's card, read back into a recipe's parts.

The golden folder is the spec repo's, RecipeImportServerSpecs, checked out
beside this repo; the environment's ``GOLDEN_FOLDER`` points the suite at
another copy of it, such as a worktree of the spec repo. Each page there,
``NAME.html``, has its kept card beside it, ``NAME.txt``: a header naming the
title, the servings and the picture, a blank line, and the card's description,
which the template writes. The paper recipes are in its ``paper/``
(``paper.py``), each one's card in the same shape. The pages, the photos and
the cards are not this public repo's to hold.

The description is read as the template writes it (``recipe_card.py``): its
first line, the time in it in minutes or in hours and minutes and the times
named apart in brackets; the alert where the card has notes; the ingredients
and their groups; the steps; and the notes, each a bullet under Aantekeningen.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from app.services.recipe_card import (
    IngredientGroup,
    RecipeParts,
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
_DURATION = r"[0-9]+ uur(?: [0-9]+ min)?|[0-9]+ min"
_FIRST_LINE = re.compile(
    r"(?P<course>.+?) voor (?P<servings>[0-9]+) (?:persoon|personen)"
    rf"(?: ca\. (?P<time>{_DURATION})(?: \((?P<times>[^)]*)\))?)?\."
)
_HOURS_AND_MINUTES = re.compile(
    r"(?P<hours>[0-9]+) uur(?: (?P<rest>[0-9]+) min)?|(?P<minutes>[0-9]+) min"
)
# Each time named apart, by the word the card names it with
_TIMES_APART = {
    "prepareren": "preparation_minutes",
    "inactief": "inactive_minutes",
    "bereiden": "cooking_minutes",
}

_ALERT = "Let op: lees de aantekeningen onderaan voordat je begint."
_INGREDIENTS = "# Ingrediënten"
_STEPS = "# Bereiden"
_NOTES = "# Aantekeningen"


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
        return card_text(
            self.parts.title,
            self.parts.servings,
            self.picture,
            write_description(self.parts),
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

    def line(self) -> str:
        """The ``Image:`` line that names this picture, as ``read`` reads it."""
        return f"{self.photo} {self.left} {self.top} {self.right} {self.bottom}"


def card_text(title: str, servings: int, picture: str | None, description: str) -> str:
    """A card in the kept cards' shape: its header, a blank line and its description."""
    return (
        f"Title: {title}\n"
        f"Persons: {servings}\n"
        f"Image: {picture or ''}\n"
        "\n"
        f"{description}\n"
    )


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
    first_line, *blocks = description.split("\n\n")
    first = _FIRST_LINE.fullmatch(first_line)
    if first is None:
        raise ValueError(f"The first line is not today's: {first_line!r}")
    alerted = blocks[:1] == [_ALERT]
    if alerted:
        blocks = blocks[1:]
    if blocks[:1] != [_INGREDIENTS]:
        raise ValueError(f"{_INGREDIENTS!r} does not follow the first line")
    blocks = blocks[1:]
    if _STEPS not in blocks:
        raise ValueError(f"The description has no {_STEPS!r}")

    at_steps = blocks.index(_STEPS)
    ingredients, groups = _read_ingredients(blocks[:at_steps])
    steps, notes = _read_steps(blocks[at_steps + 1 :])
    if alerted != bool(notes):
        raise ValueError(
            f"The alert {_ALERT!r} is there where the card has no notes, or "
            "missing where it has them"
        )
    time = first["time"]
    times_apart = _read_times_apart(first["times"] or "")
    return RecipeParts(
        title=title,
        course=first["course"],
        servings=int(first["servings"]),
        time_minutes=None if time is None else _read_duration(time),
        preparation_minutes=times_apart.get("preparation_minutes"),
        inactive_minutes=times_apart.get("inactive_minutes"),
        cooking_minutes=times_apart.get("cooking_minutes"),
        ingredients=ingredients,
        ingredient_groups=groups,
        steps=steps,
        notes=notes,
    )


def _read_duration(duration: str) -> int:
    """The minutes of a time as the card writes it: ``45 min``, ``1 uur 10 min``."""
    written = _HOURS_AND_MINUTES.fullmatch(duration)
    if written is None:
        raise ValueError(f"Not a time in minutes or in hours and minutes: {duration!r}")
    if written["minutes"] is not None:
        return int(written["minutes"])
    return int(written["hours"]) * 60 + int(written["rest"] or 0)


def _read_times_apart(times: str) -> dict[str, int]:
    """The times named apart in the first line's brackets, by their parts' names."""
    read: dict[str, int] = {}
    for time in times.split(", ") if times else []:
        name, _, duration = time.partition(" ")
        if name not in _TIMES_APART or _TIMES_APART[name] in read:
            raise ValueError(f"Not a time named apart: {time!r} in {times!r}")
        read[_TIMES_APART[name]] = _read_duration(duration)
    return read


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


def _read_steps(blocks: list[str]) -> tuple[list[str], list[str]]:
    """The steps, and the notes after them: one block of bullets under Aantekeningen."""
    steps = blocks
    notes: list[str] = []
    if _NOTES in blocks:
        at_notes = blocks.index(_NOTES)
        steps, bullets = blocks[:at_notes], blocks[at_notes + 1 :]
        if len(bullets) != 1:
            raise ValueError(f"{_NOTES!r} is not followed by one block of bullets")
        notes = [_read_note(line) for line in bullets[0].split("\n")]
    for step in steps:
        if step.startswith("# "):
            raise ValueError(f"A heading among the steps: {step!r}")
    return steps, notes


def _read_note(line: str) -> str:
    if not line.startswith("* "):
        raise ValueError(f"Not a note's bullet: {line!r}")
    return line[2:]
