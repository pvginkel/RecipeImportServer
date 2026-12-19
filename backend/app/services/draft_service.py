"""A draft of a recipe's card from a recipe page, which the model writes.

The page is the HTML the client's browser rendered. It is stripped as the
golden pages are: every ``<script>`` but the JSON-LD and every ``<style>`` is
removed, and each ``<svg>`` emptied; the rest of the page, its JSON-LD
included, goes to the model. In one call the model fills in the recipe's parts
by a JSON schema (structured outputs), names the picture among the page's own,
and picks the list among the board's, which the schema names. The template
writes the card's description from the parts. The page's tips are left off the
card: the schema has no part for them. Where no ingredient is outside a group
and the first group is headed Ingrediënten, as the card heads its ingredients,
that group's lines are the ingredients, so that the card never repeats its
heading.
"""

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, ValidationError

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException
from app.schemas.draft_schema import DraftSchema
from app.schemas.task_schema import TaskStartResponse
from app.services.base_task import BaseTask, ProgressHandle
from app.services.openai_service import OpenAIService
from app.services.recipe_card import (
    INGREDIENTS_HEADING,
    Recipe,
    RecipeParts,
    write_description,
)
from app.services.task_service import TaskService
from app.services.trello_service import TrelloService

_OPERATION = "write the draft"

_SCRIPT = re.compile(r"<script\b(?P<attributes>[^>]*)>.*?</script\s*>", re.I | re.S)
_JSON_LD = re.compile(r"""\btype\s*=\s*["']?application/ld\+json\b""", re.I)
_STYLE = re.compile(r"<style\b[^>]*>.*?</style\s*>", re.I | re.S)
_SVG_TAG = re.compile(r"<(?P<closing>/?)svg\b[^>]*?(?P<empty>/?)>", re.I)

_INSTRUCTIONS = """\
You turn a recipe page into the parts of a card in a Dutch recipe book on \
Trello. The page is its HTML as a browser showed it, with its scripts other \
than the JSON-LD, its styles and the contents of its SVG images removed; the \
link it was read from comes before it. Answer with the recipe's parts by the \
JSON schema. A fixed template writes the card from them, so give each part's \
text alone, without Markdown, numbers or bullets.

The card holds the recipe alone. The page's tips, its variations, its advice \
on making the recipe ahead or keeping it, and the like are left off the card: \
give them in no part, and do not fold them into the steps.

A page in Dutch keeps its words: write the title, the ingredients and the \
steps exactly as the page words them, its slips and typos included. Do not \
correct, rephrase, shorten, complete or merge anything. Splitting a \
preparation the page runs on as one block into its steps, as the steps part \
below says, changes none of its words: do it.

A page not in Dutch is translated into Dutch, every part of it, as a Dutch \
recipe site would word it, and its title and its headings word for word \
where Dutch allows, in the order of the page's words, such as Appel- en \
bramencrumble for Apple and blackberry crumble and Voor de vulling for For \
the filling. Every amount is then in grams and millilitres alone: where the \
page gives a metric amount beside another, such as 25g/1oz, keep the metric \
one and drop the other; convert ounces, pounds, cups, fluid ounces and pints \
to grams or millilitres. Teaspoons and tablespoons stay spoons. Write the \
units abbreviated, as the card does, such as 25 g boter, 350 ml melk, 1 tl \
kaneel and 2 el olie, and temperatures in degrees Celsius.

The parts:
- title: the recipe's name, as the page's heading shows it.
- course: the course the page names for the recipe, such as its JSON-LD's \
recipeCategory, in Dutch, such as Hoofdgerecht, Voorgerecht, Bijgerecht, \
Nagerecht, Lunch or Ontbijt; null where the page names none.
- servings: the number of persons the page's own counter shows, such as \
"Voor 4 personen" or "Serves 4", and not the JSON-LD's recipeYield where the \
two differ; the first number of a range.
- time_minutes: the recipe's total time in minutes, as the page gives it \
(PT40M is 40, "10 + 30 minuten" is 40); where it gives only the times of the \
recipe's parts, such as its preparation and its cooking, their sum; null \
where the page gives no time.
- ingredients: each ingredient one line, as the page's ingredient list shows \
it, its amount, unit and note included, such as "6 sjalotjes (in kwarten)". \
The list the page shows comes before the JSON-LD's recipeIngredient, which \
may lack the notes. The ingredients before the page's first group heading go \
here.
- ingredient_groups: each group of ingredients the page heads, such as "Voor \
de saus", under its heading as the page words it, with its ingredients. The \
lists the page gives beside its ingredients, such as its equipment and its \
times, are groups too, under the page's own heading, such as Benodigdheden or \
Tijden, one item a line as the page words it, such as "Bereidingstijd: 10 \
minuten". A heading the page gives nothing under is no group.
- steps: the preparation's steps in order, one paragraph each, without their \
numbers: as the page parts them, and where the page runs its preparation on \
as one block, that block split into its steps, each one stage of the work, \
such as making the sauce or serving the dish: the sentence or the few \
sentences of that stage together, not a paragraph for every short sentence. \
The page's words are kept: nothing reworded, dropped or added.
- picture: the absolute link of the recipe's own picture, the photo of the \
dish: the first link in the JSON-LD's image that names a picture, skipping an \
empty one; otherwise the page's own main picture of the dish. Null where the \
page has no picture of the dish.
- list: the list of the recipe book the recipe fits best, among the lists the \
schema names, by what the recipe is: its course, its main ingredient, its \
kind of dish. Always exactly one, even where none fits perfectly.
"""


class _Answer(Recipe):
    """The model's answer: the recipe, its tips left off, its picture and its list."""

    picture: str | None
    list: str


class DraftFromPageTask(BaseTask):
    """Writes the draft of a page's card; its result is a ``DraftSchema``."""

    def __init__(self, draft_service: "DraftService") -> None:
        super().__init__()
        self.draft_service = draft_service

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        return self.draft_service.draft_from_page(kwargs["link"], kwargs["html"])


class DraftService:
    """Writes drafts of recipe cards with OpenAI, on the board's lists."""

    def __init__(
        self,
        openai_service: OpenAIService,
        trello_service: TrelloService,
        task_service: TaskService,
    ) -> None:
        self.openai_service = openai_service
        self.trello_service = trello_service
        self.task_service = task_service

    def start_draft_from_page(
        self, link: str, html: str, caller_subject: str | None
    ) -> TaskStartResponse:
        """Start the task that writes the draft of the page's card.

        Raises:
            NotConfiguredException: If OpenAI's key, or Trello's key, token or
                board, is not set
        """
        missing = (
            self.openai_service.missing_settings()
            + self.trello_service.missing_settings()
        )
        if missing:
            raise NotConfiguredException(_OPERATION, missing)
        return self.task_service.start_task(
            DraftFromPageTask(self), caller_subject=caller_subject, link=link, html=html
        )

    def draft_from_page(self, link: str, html: str) -> DraftSchema:
        """The draft of the card of the page at link, whose HTML is html.

        Raises:
            ExternalServiceException: If Trello or OpenAI cannot be reached or
                refuses, or the model answers no draft
        """
        lists = self.trello_service.board_lists()
        answer = self.openai_service.answer(
            _OPERATION,
            _INSTRUCTIONS,
            f"Link: {link}\n\n{strip_page(html)}",
            "recipe_card",
            answer_schema(lists),
        )
        return read_answer(answer, link, lists)


def strip_page(html: str) -> str:
    """The page as the model reads it, stripped as the golden pages are.

    Every ``<script>`` but the JSON-LD and every ``<style>`` is removed, and
    each ``<svg>`` emptied; the rest of the page is kept as it is.
    """
    html = _SCRIPT.sub(
        lambda script: script[0] if _JSON_LD.search(script["attributes"]) else "",
        html,
    )
    return _emptied_svgs(_STYLE.sub("", html))


def _emptied_svgs(html: str) -> str:
    """The page with each outermost ``<svg>`` an empty ``<svg></svg>``."""
    kept: list[str] = []
    position = 0
    depth = 0
    for tag in _SVG_TAG.finditer(html):
        if tag["closing"]:
            if depth:
                depth -= 1
                if not depth:
                    position = tag.end()
        elif not tag["empty"]:
            if not depth:
                kept.append(html[position : tag.start()])
                kept.append("<svg></svg>")
            depth += 1
    # An <svg> never closed holds the rest of the page
    if not depth:
        kept.append(html[position:])
    return "".join(kept)


def answer_schema(lists: list[str]) -> dict[str, Any]:
    """The JSON schema the model answers by: the parts, the picture and a list."""
    schema = _Answer.model_json_schema()
    schema["properties"]["list"]["enum"] = lists
    return schema


def read_answer(answer: str, link: str, lists: list[str]) -> DraftSchema:
    """The draft the model's answer holds, for the page at link.

    Raises:
        ExternalServiceException: If the answer is not a draft by the schema,
            on one of the lists, with a picture that is a link
    """
    try:
        drafted = _Answer.model_validate_json(answer)
    except ValidationError as exc:
        raise ExternalServiceException(
            _OPERATION, f"OpenAI answered no draft by the schema: {exc}"
        ) from exc
    if drafted.list not in lists:
        raise ExternalServiceException(
            _OPERATION,
            f"OpenAI picked {drafted.list!r}, which is none of the board's lists",
        )
    drafted = _first_group_ungrouped(drafted)
    # The page's tips are left off its card
    parts = RecipeParts(**drafted.model_dump(exclude={"picture", "list"}), tips=[])
    return DraftSchema(
        title=parts.title,
        description=write_description(parts),
        list=drafted.list,
        picture=(
            None if drafted.picture is None else _picture_link(link, drafted.picture)
        ),
    )


def _first_group_ungrouped[Drafted: Recipe](drafted: Drafted) -> Drafted:
    """The recipe, its first group its ingredients where it repeats the card's heading.

    Where no ingredient is outside a group and the first group is headed as the
    card heads its ingredients, the card would read that heading with nothing
    under it, then again over every ingredient: that group's lines are the
    ingredients instead, and the other groups stay groups.
    """
    groups = drafted.ingredient_groups
    if drafted.ingredients or not groups:
        return drafted
    if groups[0].heading.strip().casefold() != INGREDIENTS_HEADING.casefold():
        return drafted
    return drafted.model_copy(
        update={"ingredients": groups[0].ingredients, "ingredient_groups": groups[1:]}
    )


def _picture_link(page_link: str, picture: str) -> str:
    """The picture's link, absolute: a relative one is the page's."""
    link = urljoin(page_link, picture)
    if not picture or urlsplit(link).scheme not in ("http", "https"):
        raise ExternalServiceException(
            _OPERATION, f"OpenAI named a picture that is no link: {picture!r}"
        )
    return link
