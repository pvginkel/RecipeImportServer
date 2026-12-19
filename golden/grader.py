"""The grader: the model judges a translated page's draft against its kept card.

A page not in Dutch is translated anew on every draft, its lines worded
otherwise each time. The grader is the model the app writes a page's draft
with, on the app's key, whichever model wrote the draft: it is given each line
of the kept card beside the draft's line in its place, its title, its
ingredient lines and its groups' and tips' headings, and answers by a JSON
schema (structured outputs), a verdict per line, whether the two are the same
dish, the same ingredient, the same group or the same tip, the wording free.
"""

import json
from dataclasses import dataclass
from typing import Any, Literal

from app.services.openai_service import OpenAIService

_OPERATION = "grade the draft"

_INSTRUCTIONS = """\
You check the draft of a recipe card against the card kept for the same \
recipe page. The page is not in Dutch, and each card is a translation of it \
into Dutch of its own, so the two word the same recipe differently. You get \
the kept card's lines, each beside the draft's line in its place, numbered: \
the recipe's title, an ingredient line, an ingredient group's heading or a \
tip's heading. For each line, judge whether the draft's line is the same \
dish, the same ingredient, the same group or the same tip as the kept card's.

Judge as a cook, not as a translator. The wording is free, and so is how \
precisely a translation renders a word: one card may render it more loosely \
or more exactly than the other. Two titles are the same where they name \
the same dish, its words in another order or joined otherwise, such as Kip \
met citroen en tijm and Citroen-tijmkip; not where they name another dish, \
such as appeltaart for appelcrumble, even of the same ingredients. Two \
ingredient lines are the same where a cook would take them for the same \
ingredient of the dish: another word for it, a near synonym, the page's own \
English name in one and a Dutch name in the other, a looser or a more exact \
name for the same thing, such as suiker or kristalsuiker, or eieren or \
scharreleieren; another spelling or order; a note worded otherwise, added or \
left out. They are not the same where the dish would change: another \
ingredient, such as cream for milk, oil for butter, salt for sugar or raisins \
for chocolate. Two group headings are the same where they head the same \
part of the dish, and two tip headings where they head the same advice, such \
as Bewaren and Zo bewaar je het, or Tips and Kooktips; not where they head \
advice about another matter.

The amounts are compared apart, by their numbers: judge what a line names, \
not how much of it.

Answer by the JSON schema: for each line, the reason in one sentence, then \
whether the two are the same.
"""


@dataclass(frozen=True)
class Pair:
    """A line of the kept card, and the draft's line in its place."""

    # Where the line is in the card, as a red names it
    field: str
    kind: Literal["dish", "ingredient", "ingredient group", "tip"]
    kept: str
    draft: str


@dataclass(frozen=True)
class Verdict:
    """The grader's verdict on a pair: whether its two lines are the same."""

    same: bool
    reason: str


class Grader:
    """Judges pairs of lines with the model, on the app's OpenAI service."""

    def __init__(self, openai_service: OpenAIService) -> None:
        self.openai_service = openai_service

    def verdicts(self, pairs: list[Pair]) -> list[Verdict]:
        """A verdict on each pair, in the pairs' order, in one call."""
        if not pairs:
            return []
        lines = [
            {"line": number, "kind": pair.kind, "kept": pair.kept, "draft": pair.draft}
            for number, pair in enumerate(pairs, 1)
        ]
        answer = json.loads(
            self.openai_service.answer(
                _OPERATION,
                _INSTRUCTIONS,
                json.dumps(lines, ensure_ascii=False, indent=1),
                "verdicts",
                _schema(len(pairs)),
            )
        )
        return [
            Verdict(same=verdict["same"], reason=verdict["reason"])
            for verdict in (answer[_key(number)] for number in range(1, len(pairs) + 1))
        ]


def _schema(count: int) -> dict[str, Any]:
    """The answer's schema: one verdict for each line, by its number."""
    verdict = {
        "type": "object",
        "properties": {"reason": {"type": "string"}, "same": {"type": "boolean"}},
        "required": ["reason", "same"],
        "additionalProperties": False,
    }
    keys = [_key(number) for number in range(1, count + 1)]
    return {
        "type": "object",
        "properties": dict.fromkeys(keys, verdict),
        "required": keys,
        "additionalProperties": False,
    }


def _key(number: int) -> str:
    return f"line_{number}"
