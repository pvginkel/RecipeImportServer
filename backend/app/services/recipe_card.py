"""A recipe's parts, and the template that writes a card's description from them.

The description is today's boodschappen.nl card, to the byte, but for its
units, which it abbreviates:

- the first line is ``<Course> voor N personen ca. M min.``: ``persoon`` for
  one, the time dropped when it is unknown, the course ``Hoofdgerecht`` when it
  is;
- ``# Ingrediënten``, its ingredients one per bullet, and each group under a
  ``## <group>`` heading of its own (``## Benodigdheden`` and ``## Tijden``
  among them);
- ``# Bereiden``, whatever the page calls its steps, the steps as paragraphs,
  unnumbered;
- each tip as ``# <heading>`` and its paragraphs.

A bullet opens on a capital and ends on one full stop, its decimals written as
fractions and each unit after an amount abbreviated: ``1 kilo aardappels`` is
``1 kg aardappels``, and gram, kilogram, milliliter, liter, deciliter,
centiliter, eetlepel and theelepel are g, kg, ml, l, dl, cl, el and tl. Every
part is one line, its runs of whitespace one space, and a blank line parts the
blocks.
"""

import re

from pydantic import BaseModel, ConfigDict

_DEFAULT_COURSE = "Hoofdgerecht"

# The heading the card gives its ingredients, over those of no group
INGREDIENTS_HEADING = "Ingrediënten"

# The decimals an amount is written with, as the fraction that replaces each:
# 0.5 or 0,5 is ½, 1.25 is 1¼
_FRACTIONS = {
    "5": "½",
    "25": "¼",
    "75": "¾",
    "33": "⅓",
    "67": "⅔",
    "17": "⅙",
    "83": "⅚",
}
_DECIMAL = re.compile(r"([0-9]+)[.,]([0-9]+)")

# The units a bullet abbreviates, each as its abbreviation, where the word
# follows an amount, a digit or a fraction, and one space: 3 eetlepels is 3 el
_ABBREVIATIONS = {
    "gram": "g",
    "kilogram": "kg",
    "kilo": "kg",
    "milliliter": "ml",
    "liter": "l",
    "deciliter": "dl",
    "centiliter": "cl",
    "eetlepel": "el",
    "eetlepels": "el",
    "theelepel": "tl",
    "theelepels": "tl",
}
_UNIT = re.compile(r"(?<=[0-9½¼¾⅓⅔⅙⅚] )(?P<unit>" + "|".join(_ABBREVIATIONS) + r")\b")


class IngredientGroup(BaseModel):
    """Ingredients under a heading of their own, such as "Voor de saus"."""

    model_config = ConfigDict(extra="forbid")

    heading: str
    ingredients: list[str]


class Tip(BaseModel):
    """A tip under its own heading, such as "Bereidingstip" or "Variatie"."""

    model_config = ConfigDict(extra="forbid")

    heading: str
    paragraphs: list[str]


class Recipe(BaseModel):
    """A recipe as a card holds it, but for its tips, its picture and its list.

    A page's draft is this: the page's tips are left off its card. Every field
    is required and no other is allowed, as a JSON schema for the model's
    structured outputs must have it.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    # None where the recipe names no course
    course: str | None
    servings: int
    # None where the recipe gives no time
    time_minutes: int | None
    # The ingredients before the first group, under no heading of their own
    ingredients: list[str]
    ingredient_groups: list[IngredientGroup]
    steps: list[str]


class RecipeParts(Recipe):
    """A recipe as a card holds it, but for its picture and its list.

    The title is the card's name; the description is written from the rest.
    """

    # Under the steps, each under its own heading
    tips: list[Tip]


def write_description(parts: RecipeParts) -> str:
    """The card's description, in today's format, without a closing newline."""
    blocks = [_first_line(parts), f"# {INGREDIENTS_HEADING}"]
    if parts.ingredients:
        blocks.append(_bullets(parts.ingredients))
    for group in parts.ingredient_groups:
        blocks.append(f"## {_capitalised(_one_line(group.heading))}")
        if group.ingredients:
            blocks.append(_bullets(group.ingredients))
    blocks.append("# Bereiden")
    blocks.extend(_one_line(step) for step in parts.steps)
    for tip in parts.tips:
        blocks.append(f"# {_capitalised(_one_line(tip.heading))}")
        blocks.extend(_one_line(paragraph) for paragraph in tip.paragraphs)
    return "\n\n".join(blocks)


def _first_line(parts: RecipeParts) -> str:
    course = _capitalised(_one_line(parts.course or _DEFAULT_COURSE))
    persons = "persoon" if parts.servings == 1 else "personen"
    line = f"{course} voor {parts.servings} {persons}"
    if parts.time_minutes is not None:
        line += f" ca. {parts.time_minutes} min"
    return f"{line}."


def _bullets(ingredients: list[str]) -> str:
    return "\n".join(f"* {_ingredient(ingredient)}" for ingredient in ingredients)


def _ingredient(ingredient: str) -> str:
    text = _capitalised(_abbreviated(_with_fractions(_one_line(ingredient))))
    return f"{text.rstrip('.')}."


def _with_fractions(text: str) -> str:
    def fraction(match: re.Match[str]) -> str:
        whole, decimals = match.groups()
        if decimals not in _FRACTIONS:
            return match.group(0)
        return ("" if whole == "0" else whole) + _FRACTIONS[decimals]

    return _DECIMAL.sub(fraction, text)


def _abbreviated(text: str) -> str:
    return _UNIT.sub(lambda match: _ABBREVIATIONS[match["unit"]], text)


def _capitalised(text: str) -> str:
    return text[:1].upper() + text[1:]


def _one_line(text: str) -> str:
    return " ".join(text.split())
