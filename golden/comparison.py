"""A draft compared with its page's kept card, by field, as the design compares them.

- The title, the course, the servings and the time, exactly.
- Each ingredient line, after normalising its spaces, under its group.
- The ingredient groups and the tips present: the same headings.
- The steps' text close to the kept card's: their words' similarity (below) at
  least ``STEPS_BAR``. No two kept cards' steps reach it.
- The picture the kept card names.

The steps' similarity is difflib's ratio of the two texts' words, lowercased,
taken as sequences: twice the words the longest matching blocks hold, over the
words of both texts together; 1 for the same words in the same order.
"""

import difflib
import re
from dataclasses import dataclass

from app.services.recipe_card import RecipeParts

STEPS_BAR = 0.6

_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Difference:
    """A field the draft does not hold as the kept card does."""

    field: str
    kept: object
    draft: object

    def __str__(self) -> str:
        return f"{self.field}\n  kept:  {self.kept!r}\n  draft: {self.draft!r}"


def differences(
    kept: RecipeParts,
    kept_picture: str | None,
    draft: RecipeParts,
    draft_picture: str | None,
) -> list[Difference]:
    """Every field in which the draft is not the kept card, as the design compares."""
    found: list[Difference] = []

    def exactly(field: str, kept_value: object, draft_value: object) -> None:
        if kept_value != draft_value:
            found.append(Difference(field, kept_value, draft_value))

    exactly("title", kept.title, draft.title)
    exactly("course", kept.course, draft.course)
    exactly("servings", kept.servings, draft.servings)
    exactly("time", kept.time_minutes, draft.time_minutes)
    exactly("ingredients", _lines(kept.ingredients), _lines(draft.ingredients))
    exactly(
        "ingredient groups",
        [group.heading for group in kept.ingredient_groups],
        [group.heading for group in draft.ingredient_groups],
    )
    draft_groups = {group.heading: group for group in draft.ingredient_groups}
    for group in kept.ingredient_groups:
        if group.heading in draft_groups:
            exactly(
                f"ingredients under {group.heading!r}",
                _lines(group.ingredients),
                _lines(draft_groups[group.heading].ingredients),
            )
    exactly(
        "tips",
        [tip.heading for tip in kept.tips],
        [tip.heading for tip in draft.tips],
    )
    similarity = steps_similarity(kept.steps, draft.steps)
    if similarity < STEPS_BAR:
        found.append(
            Difference(
                f"steps, similarity {similarity:.2f} under {STEPS_BAR}",
                kept.steps,
                draft.steps,
            )
        )
    exactly("picture", kept_picture, draft_picture)
    return found


def steps_similarity(kept: list[str], draft: list[str]) -> float:
    """How close the draft's steps are to the kept ones, from 0 to 1 (the same words)."""
    return difflib.SequenceMatcher(
        None, _words(kept), _words(draft), autojunk=False
    ).ratio()


def _lines(ingredients: list[str]) -> list[str]:
    return [" ".join(line.split()) for line in ingredients]


def _words(paragraphs: list[str]) -> list[str]:
    return _WORD.findall(" ".join(paragraphs).lower())
