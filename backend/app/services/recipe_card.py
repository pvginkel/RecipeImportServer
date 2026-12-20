"""A recipe's parts, and the template that writes a card's description from them.

The description is today's boodschappen.nl card, to the byte, but for its
units, which it abbreviates, its times, which it names apart, and its notes:

- the first line is ``<Course> voor N personen ca. <time> (<times>).``:
  ``persoon`` for one, the course ``Hoofdgerecht`` when it is unknown. It
  opens on the course and the persons as it always has: an Android app
  rewrites the persons there. The time is the recipe's total, or where it
  gives none the sum of the times it names apart, in minutes under an hour
  and in hours and minutes from one: ``45 min``, ``1 uur``, ``1 uur 10 min``.
  The times in brackets are those it names apart, where it names two or more,
  each as ``prepareren``, ``inactief`` or ``bereiden`` and its time, in that
  order: ``ca. 1 uur 30 min (prepareren 30 min, bereiden 1 uur)``. Without a
  time, the line ends at the persons;
- where the recipe has notes, the alert ``Let op: lees de aantekeningen
  onderaan voordat je begint.``, before the ingredients;
- ``# Ingrediënten``, its ingredients one per bullet, and each group under a
  ``## <group>`` heading of its own (``## Benodigdheden`` among them, but
  never the times, which the first line alone gives);
- ``# Bereiden``, whatever the page calls its steps, the steps as paragraphs,
  unnumbered;
- where the recipe has notes, ``# Aantekeningen``, its notes one per bullet.

An ingredient's bullet opens on a capital and ends on one full stop, its
decimals written as fractions and each unit after an amount abbreviated:
``1 kilo aardappels`` is ``1 kg aardappels``, and gram, kilogram, milliliter,
liter, deciliter, centiliter, eetlepel and theelepel are g, kg, ml, l, dl, cl,
el and tl. A note's bullet is the note as written. Every part is one line,
its runs of whitespace one space, and a blank line parts the blocks.
"""

import re

from pydantic import BaseModel, ConfigDict

_DEFAULT_COURSE = "Hoofdgerecht"

# The heading the card gives its ingredients, over those of no group
INGREDIENTS_HEADING = "Ingrediënten"

# The heading of the notes, under the steps, and the alert after the first line
# of a card that has them
NOTES_HEADING = "Aantekeningen"
NOTES_ALERT = "Let op: lees de aantekeningen onderaan voordat je begint."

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


class Recipe(BaseModel):
    """A recipe as a card holds it, but for its notes, its picture and its list.

    A page's draft is this: the page's tips are left off its card. Every field
    is required and no other is allowed, as a JSON schema for the model's
    structured outputs must have it.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    # None where the recipe names no course
    course: str | None
    servings: int
    # The recipe's total time; None where the recipe gives no time
    time_minutes: int | None
    # The times the recipe names apart, by what each is: the work by hand, the
    # wait while the dish rests, rises, cools, sets or marinates, and the time
    # on the heat or in the oven. None for one it does not name apart
    preparation_minutes: int | None
    inactive_minutes: int | None
    cooking_minutes: int | None
    # The ingredients before the first group, under no heading of their own
    ingredients: list[str]
    ingredient_groups: list[IngredientGroup]
    steps: list[str]


class RecipeParts(Recipe):
    """A recipe as a card holds it, but for its picture and its list.

    The title is the card's name; the description is written from the rest.
    """

    # The notes written on a printed recipe, under the steps; a page has none
    notes: list[str]


def write_description(parts: RecipeParts) -> str:
    """The card's description, in today's format, without a closing newline."""
    blocks = [_first_line(parts)]
    if parts.notes:
        blocks.append(NOTES_ALERT)
    blocks.append(f"# {INGREDIENTS_HEADING}")
    if parts.ingredients:
        blocks.append(_bullets(parts.ingredients))
    for group in parts.ingredient_groups:
        blocks.append(f"## {_capitalised(_one_line(group.heading))}")
        if group.ingredients:
            blocks.append(_bullets(group.ingredients))
    blocks.append("# Bereiden")
    blocks.extend(_one_line(step) for step in parts.steps)
    if parts.notes:
        blocks.append(f"# {NOTES_HEADING}")
        blocks.append("\n".join(f"* {_one_line(note)}" for note in parts.notes))
    return "\n\n".join(blocks)


def _first_line(parts: RecipeParts) -> str:
    course = _capitalised(_one_line(parts.course or _DEFAULT_COURSE))
    persons = "persoon" if parts.servings == 1 else "personen"
    line = f"{course} voor {parts.servings} {persons}"
    named = [
        (name, minutes)
        for name, minutes in (
            ("prepareren", parts.preparation_minutes),
            ("inactief", parts.inactive_minutes),
            ("bereiden", parts.cooking_minutes),
        )
        if minutes is not None
    ]
    total = parts.time_minutes
    if total is None and named:
        total = sum(minutes for _, minutes in named)
    if total is not None:
        line += f" ca. {_duration(total)}"
    if len(named) > 1:
        times = ", ".join(f"{name} {_duration(minutes)}" for name, minutes in named)
        line += f" ({times})"
    return f"{line}."


def _duration(minutes: int) -> str:
    """The time in minutes under an hour, in hours and minutes from one."""
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} uur {rest} min" if rest else f"{hours} uur"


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
