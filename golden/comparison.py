"""A draft compared with its page's kept card, by field.

A page in Dutch is compared as the design compares:

- The title, the course, the servings and the time, exactly.
- Each ingredient line, after normalising its spaces, under its group.
- The ingredient groups and the tips present: the same headings.
- The steps' text close to the kept card's: their words' similarity (below) at
  least ``STEPS_BAR``. No two kept cards' steps reach it.
- The steps in several paragraphs where the kept card's are: a draft that runs
  them on as one paragraph fails, however it parts them otherwise.
- The picture the kept card names.

A page not in Dutch, by its ``<html lang>``, is translated anew on every draft,
its title and its lines worded otherwise each time. Its title is the same dish
by the grader (``grader.py``), the wording free. Its ingredient lines, its
groups and its tips are paired with the kept card's in their places: as many of
each, each ingredient line's amounts, its numbers, exactly, and each ingredient
line and each group's and tip's heading the same ingredient, group or tip by
the grader, the wording free. Its other fields are compared as a Dutch page's.

The steps' similarity is difflib's ratio of the two texts' words, lowercased,
taken as sequences: twice the words the longest matching blocks hold, over the
words of both texts together; 1 for the same words in the same order.

A paper recipe's draft is compared as a page's in its language, but for its
picture, which Mariska adjusts in her review: it is on the kept card's photo,
and its box overlaps the kept one by at least ``BOX_BAR``. The overlap is the
pixels both boxes hold over the pixels either holds: 1 for the same box, 0 for
two that do not touch. A kept card without a picture takes a draft without one.
"""

import difflib
import re
from dataclasses import dataclass

from app.services.recipe_card import RecipeParts
from grader import Grader, Pair
from kept_cards import PhotoPicture

STEPS_BAR = 0.6
BOX_BAR = 0.3

_WORD = re.compile(r"\w+")
# A number as the template writes it: whole, with decimals, or a fraction
_AMOUNT = re.compile(r"[0-9]+(?:[.,][0-9]+)?[½¼¾⅓⅔⅙⅚]?|[½¼¾⅓⅔⅙⅚]")
_HTML_LANG = re.compile(
    r"""<html\b[^>]*?\s(?:xml:)?lang\s*=\s*["']?(?P<lang>[\w-]+)""", re.I
)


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
    """Every field in which a Dutch page's draft is not the kept card."""
    return [
        *recipe_differences(kept, draft),
        *_exactly("picture", kept_picture, draft_picture),
    ]


def recipe_differences(kept: RecipeParts, draft: RecipeParts) -> list[Difference]:
    """Every part but the picture in which a Dutch recipe's draft is not the kept card."""
    found = _exactly("title", kept.title, draft.title)
    found.extend(_course_servings_and_time(kept, draft))
    found.extend(
        _exactly("ingredients", _lines(kept.ingredients), _lines(draft.ingredients))
    )
    found.extend(
        _exactly(
            "ingredient groups",
            [group.heading for group in kept.ingredient_groups],
            [group.heading for group in draft.ingredient_groups],
        )
    )
    draft_groups = {group.heading: group for group in draft.ingredient_groups}
    for group in kept.ingredient_groups:
        if group.heading in draft_groups:
            found.extend(
                _exactly(
                    f"ingredients under {group.heading!r}",
                    _lines(group.ingredients),
                    _lines(draft_groups[group.heading].ingredients),
                )
            )
    found.extend(
        _exactly(
            "tips",
            [tip.heading for tip in kept.tips],
            [tip.heading for tip in draft.tips],
        )
    )
    found.extend(_steps(kept, draft))
    return found


def translated_differences(
    kept: RecipeParts,
    kept_picture: str | None,
    draft: RecipeParts,
    draft_picture: str | None,
    grader: Grader,
) -> list[Difference]:
    """Every field in which a translated page's draft is not the kept card.

    Its title by the grader's verdict; its ingredient lines, groups and tips
    by their places, their amounts and the grader's verdicts; its other fields
    as a Dutch page's.
    """
    return [
        *translated_recipe_differences(kept, draft, grader),
        *_exactly("picture", kept_picture, draft_picture),
    ]


def translated_recipe_differences(
    kept: RecipeParts, draft: RecipeParts, grader: Grader
) -> list[Difference]:
    """Every part but the picture in which a translated recipe's draft is not the kept card."""
    found = _course_servings_and_time(kept, draft)
    pairs = [Pair("title", "dish", kept.title, draft.title)]
    sections = [("ingredients", kept.ingredients, draft.ingredients)]
    if len(kept.ingredient_groups) == len(draft.ingredient_groups):
        for number, (kept_group, draft_group) in enumerate(
            zip(kept.ingredient_groups, draft.ingredient_groups, strict=True), 1
        ):
            pairs.append(
                Pair(
                    f"ingredient group {number}",
                    "ingredient group",
                    kept_group.heading,
                    draft_group.heading,
                )
            )
            sections.append(
                (
                    f"ingredients under {kept_group.heading!r}",
                    kept_group.ingredients,
                    draft_group.ingredients,
                )
            )
    else:
        found.append(
            Difference(
                "ingredient groups",
                [group.heading for group in kept.ingredient_groups],
                [group.heading for group in draft.ingredient_groups],
            )
        )
    for field, kept_lines, draft_lines in sections:
        if len(kept_lines) != len(draft_lines):
            found.append(Difference(field, _lines(kept_lines), _lines(draft_lines)))
            continue
        for number, (kept_line, draft_line) in enumerate(
            zip(kept_lines, draft_lines, strict=True), 1
        ):
            found.extend(
                _exactly(
                    f"{field}, line {number}, its amounts",
                    amounts(kept_line),
                    amounts(draft_line),
                )
            )
            pairs.append(
                Pair(f"{field}, line {number}", "ingredient", kept_line, draft_line)
            )
    if len(kept.tips) == len(draft.tips):
        pairs.extend(
            Pair(f"tip {number}", "tip", kept_tip.heading, draft_tip.heading)
            for number, (kept_tip, draft_tip) in enumerate(
                zip(kept.tips, draft.tips, strict=True), 1
            )
        )
    else:
        found.append(
            Difference(
                "tips",
                [tip.heading for tip in kept.tips],
                [tip.heading for tip in draft.tips],
            )
        )
    found.extend(
        Difference(
            f"{pair.field}, not the same {pair.kind}: {verdict.reason}",
            pair.kept,
            pair.draft,
        )
        for pair, verdict in zip(pairs, grader.verdicts(pairs), strict=True)
        if not verdict.same
    )
    found.extend(_steps(kept, draft))
    return found


def photo_picture_differences(
    kept: PhotoPicture | None, draft: PhotoPicture | None
) -> list[Difference]:
    """A paper recipe's picture on another photo, or a box overlapping the kept one under the bar."""
    if kept is None or draft is None or kept.photo != draft.photo:
        return _exactly("picture", kept, draft)
    overlap = box_overlap(kept, draft)
    if overlap < BOX_BAR:
        return [
            Difference(
                f"picture's box, overlap {overlap:.2f} under {BOX_BAR}", kept, draft
            )
        ]
    return []


def box_overlap(kept: PhotoPicture, draft: PhotoPicture) -> float:
    """The pixels both boxes hold over the pixels either holds, from 0 to 1."""
    width = min(kept.right, draft.right) - max(kept.left, draft.left)
    height = min(kept.bottom, draft.bottom) - max(kept.top, draft.top)
    both = max(width, 0) * max(height, 0)
    either = _area(kept) + _area(draft) - both
    return both / either


def in_dutch(html: str) -> bool:
    """Whether the page is in Dutch, by its ``<html lang>``.

    Raises:
        ValueError: If the page's ``<html>`` names no language
    """
    lang = _HTML_LANG.search(html)
    if lang is None:
        raise ValueError("The page's <html> names no language")
    return lang["lang"].lower().split("-")[0] == "nl"


def amounts(line: str) -> list[str]:
    """The line's amounts: its numbers, in their order."""
    return _AMOUNT.findall(line)


def steps_similarity(kept: list[str], draft: list[str]) -> float:
    """How close the draft's steps are to the kept ones, from 0 to 1 (the same words)."""
    return difflib.SequenceMatcher(
        None, _words(kept), _words(draft), autojunk=False
    ).ratio()


def _course_servings_and_time(
    kept: RecipeParts, draft: RecipeParts
) -> list[Difference]:
    """The course, the servings and the time, exactly."""
    return [
        *_exactly("course", kept.course, draft.course),
        *_exactly("servings", kept.servings, draft.servings),
        *_exactly("time", kept.time_minutes, draft.time_minutes),
    ]


def _steps(kept: RecipeParts, draft: RecipeParts) -> list[Difference]:
    """The steps under the bar or run on as one paragraph."""
    found: list[Difference] = []
    similarity = steps_similarity(kept.steps, draft.steps)
    if similarity < STEPS_BAR:
        found.append(
            Difference(
                f"steps, similarity {similarity:.2f} under {STEPS_BAR}",
                kept.steps,
                draft.steps,
            )
        )
    if len(kept.steps) > 1 and len(draft.steps) == 1:
        found.append(Difference("steps' paragraphs", len(kept.steps), len(draft.steps)))
    return found


def _area(box: PhotoPicture) -> int:
    return (box.right - box.left) * (box.bottom - box.top)


def _exactly(field: str, kept: object, draft: object) -> list[Difference]:
    return [] if kept == draft else [Difference(field, kept, draft)]


def _lines(ingredients: list[str]) -> list[str]:
    return [" ".join(line.split()) for line in ingredients]


def _words(paragraphs: list[str]) -> list[str]:
    return _WORD.findall(" ".join(paragraphs).lower())
