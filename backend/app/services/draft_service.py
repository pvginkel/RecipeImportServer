"""A draft of a recipe's card, which the model writes: from a recipe page, or from photos of paper.

The page is the HTML the client's browser rendered. It is stripped as the
golden pages are: every ``<script>`` but the JSON-LD and every ``<style>`` is
removed, and each ``<svg>`` emptied; the rest of the page, its JSON-LD
included, goes to the model. In one call the model fills in the recipe's parts
by a JSON schema (structured outputs), names the picture among the page's own,
and picks the list among the board's, which the schema names. The parts hold
the recipe's total time and, where the page names them apart, its preparation,
inactive and cooking times; a page not in Dutch is translated, but for its
title. The template writes the card's description from the parts. The page's
tips are left off the card: the schema has no part for them, and the card has
no notes. Where no ingredient is outside a group and the first group is headed
Ingrediënten, as the card heads its ingredients, that group's lines are the
ingredients, so that the card never repeats its heading.

Photos of a paper recipe's pages go to the model in their order, in one call,
each as it was sent, never turned, with its size: the picture's box is in its
pixels. The draft is a page's, read the same way, but for two parts. The notes
written on a printed recipe are its card's notes, under Aantekeningen, a note
beside a line of the card after that line and a colon. Its picture is a box on
one of the photos, which the model names by its place among them; the box is
kept inside that photo. The photos travel in the task's arguments, which the
service drops once the task has run, never in the task itself, which it keeps.
"""

import re
from typing import Any
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, ConfigDict, ValidationError

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException
from app.schemas.draft_schema import (
    DraftFromPhotosSchema,
    DraftSchema,
    PhotoBoxSchema,
    PhotoPictureSchema,
)
from app.schemas.task_schema import TaskStartResponse
from app.services.base_task import BaseTask, ProgressHandle
from app.services.openai_service import OpenAIService
from app.services.pictures import require_jpeg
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

A page not in Dutch is translated into Dutch, every part of it but its \
title (below), as a Dutch recipe site would word it, and its headings word \
for word where Dutch allows, in the order of the page's words, such as Voor \
de vulling for For the filling. Every amount is then in grams and \
millilitres alone: where the page gives a metric amount beside another, such \
as 25g/1oz, keep the metric one and drop the other; convert ounces, pounds, \
cups, fluid ounces and pints to grams or millilitres. Teaspoons and \
tablespoons stay spoons. Write the units abbreviated, as the card does, such \
as 25 g boter, 350 ml melk, 1 tl kaneel and 2 el olie, and temperatures in \
degrees Celsius.

The parts:
- title: the recipe's name, as the page's heading shows it, in the page's \
own language: never translated, also where the rest of the card is.
- course: the course the page names for the recipe, such as its JSON-LD's \
recipeCategory, in Dutch, such as Hoofdgerecht, Voorgerecht, Bijgerecht, \
Nagerecht, Lunch or Ontbijt; null where the page names none.
- servings: the number of persons the page's own counter shows, such as \
"Voor 4 personen" or "Serves 4", and not the JSON-LD's recipeYield where the \
two differ; the first number of a range.
- time_minutes: the recipe's total time in minutes, as the page gives it \
(PT40M is 40, "10 + 30 minuten" is 40, "Total Time: 25 hr 35 min" is 1535); \
where it gives only the times of the recipe's parts, such as its preparation \
and its cooking, their sum; null where the page gives no time. A time a \
step names, such as how long the dish stands or is in the oven, is no time \
of the recipe's.
- preparation_minutes, inactive_minutes and cooking_minutes: where the page \
names the recipe's times apart, each of them in minutes, put by what the \
time is, not by what the page calls it. preparation_minutes is the work by \
hand, such as Prep, Prepare, Bereidingstijd or the JSON-LD's prepTime; \
inactive_minutes the wait while the dish rests, rises, cools, sets or \
marinates, such as Inactive, Wachttijd or Rusttijd; cooking_minutes the time \
on the heat or in the oven, such as Cook, Oventijd, Kooktijd, Baktijd or the \
JSON-LD's cookTime. Each is null where the page does not name that time \
apart, and all three are null where the page gives one time alone, such as \
"30 min. bereiden", "30 minuten" or the JSON-LD's totalTime alone. So the \
JSON-LD's prepTime PT30M and cookTime PT1H, shown as "Prepare: less than 30 \
mins" and "Cook: 30 mins to 1 hour", are 30 and 60, inactive_minutes null; \
"10 + 30 minuten" with "Bereidingstijd: 10 minuten" and "oventijd: 30 \
minuten" is 10 and 30, inactive_minutes null; and "Total Time: 25 hr 35 min, \
Prep: 35 min, Inactive: 24 hr, Cook: 1 hr" is 35, 1440 and 60. A time a step \
names is none of these either.
- ingredients: each ingredient one line, as the page's ingredient list shows \
it, its amount, unit and note included, such as "6 sjalotjes (in kwarten)". \
The list the page shows comes before the JSON-LD's recipeIngredient, which \
may lack the notes. The ingredients before the page's first group heading go \
here.
- ingredient_groups: each group of ingredients the page heads, such as "Voor \
de saus", under its heading as the page words it, with its ingredients. A \
list the page gives beside its ingredients, such as its equipment, is a group \
too, under the page's own heading, such as Benodigdheden, one item a line as \
the page words it. The page's times are no group, also where the page lists \
them beside its ingredients, such as under Tijden: the time parts above give \
them, and the card shows them once, at its top. A heading the page gives \
nothing under is no group.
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


_PHOTOS_INSTRUCTIONS = """\
You type a paper recipe out into the parts of a card in a Dutch recipe book \
on Trello. You get photos of its pages, printed or handwritten, in their \
order, each after its caption, which gives its place among the photos, \
counting from 0, and its size in pixels. A page may lie sideways or upside \
down in its photo: read it as it lies. Answer with the recipe's parts by the \
JSON schema. A fixed template writes the card from them, so give each \
part's text alone, without Markdown, numbers or bullets.

The card holds one recipe. Where the photos show several, it is the first \
one they show whole, reading from the top of the first photo; leave the \
others off. A recipe whose last page is missing ends where its photos end: \
type it out as far as they go, a step cut off mid-sentence included, and \
complete nothing.

The card holds the recipe alone. What the paper prints around it is left \
off: a site's name, header and link, a credit, a picture's caption, a level, \
a button, a page number, a menu suggestion. So are the recipe's tips, its \
variations, its advice on making it ahead or keeping it, and the like: give \
them in no part, and do not fold them into the steps. A heading with nothing \
under it is neither a group nor a step.

Notes written by hand on a printed recipe are no part of the printed recipe, \
which stays as printed: give each one in the notes part, below. A mark with \
no words, such as an arrow, a tick or a scribble, is no note. A handwritten \
recipe has no notes: its words are the recipe, and what is no part of it, \
such as a greeting or a joke at its foot, is left off.

A recipe in Dutch keeps its words: write the ingredients and the steps \
exactly as the paper words them, its slips and typos included, its \
abbreviations and fractions as written, and its words apart or together as \
written: a compound written in two parts stays in two, such as kippen soep. \
Do not correct, rephrase, shorten, complete or merge anything. Splitting a \
preparation the paper runs on as one block into its steps, as the steps part \
below says, changes none of its words: do it.

A recipe not in Dutch is translated into Dutch, every part of it but its \
title (below), as a Dutch recipe site would word it, and its headings word \
for word where Dutch allows, in the order of the paper's words, such as Voor \
de vulling for For the filling. Every amount is then in grams and \
millilitres alone: where the paper gives a metric amount beside another, \
such as 25g/1oz, keep the metric one and drop the other; convert ounces, \
pounds, cups, fluid ounces and pints to grams or millilitres, each rounded \
to the whole gram or millilitre: an ounce is 28.35 g and a pound 16 ounces; \
a cup of a liquid is 240 ml, and a cup of anything else is what it weighs \
in grams, such as 125 g of flour or 200 g of sugar. Teaspoons and \
tablespoons stay spoons. Write the units abbreviated, as the card does, such \
as 25 g boter, 350 ml melk, 1 tl kaneel and 2 el olie, and temperatures in \
degrees Celsius.

The parts:
- title: the recipe's name, as the paper heads it, in the paper's own \
language: never translated, also where the rest of the card is. Where the \
paper names none, as a handwritten recipe often does, its first line already \
an ingredient, the dish's plain name as a Dutch cook calls it: its main \
ingredient and its kind of dish, in one word where Dutch allows, such as \
Perentaart, Bananenbrood or Kippensoep.
- course: the course the paper names for the recipe, in Dutch, such as \
Hoofdgerecht, Voorgerecht, Bijgerecht, Nagerecht, Lunch or Ontbijt. Where it \
names none, the dish's course: a cake, a tart or another sweet dish is \
Nagerecht.
- servings: the number of persons the paper says the recipe serves, the \
first number of a range. Where it names none, as a cake's yield does not, \
the number of persons its amounts serve: a whole cake or tart, round or on a \
baking tray, serves 12.
- time_minutes: the recipe's total time in minutes, as the paper gives it \
("Total Time: 1 hr 10 min" is 70, "Total Time: 25 hr 35 min" is 1535); where \
it gives only the times of the recipe's parts, such as its preparation and \
its cooking, their sum; null where the paper gives the recipe no time. A \
time a step names, such as how long the dish is in the oven, is no time of \
the recipe's.
- preparation_minutes, inactive_minutes and cooking_minutes: where the paper \
names the recipe's times apart, each of them in minutes, put by what the \
time is, not by what the paper calls it. preparation_minutes is the work by \
hand, such as Prep, Prepare or Bereidingstijd; inactive_minutes the wait \
while the dish rests, rises, cools, sets or marinates, such as Inactive, \
Wachttijd or Rusttijd; cooking_minutes the time on the heat or in the oven, \
such as Cook, Oventijd, Kooktijd or Baktijd. Each is null where the paper \
does not name that time apart, and all three are null where the paper gives \
one time alone, such as "30 minuten". So "Total Time: 25 hr 35 min, Prep: 35 \
min, Inactive: 24 hr, Cook: 1 hr" is 35, 1440 and 60; "Prepare: less than 30 \
mins" and "Cook: 30 mins to 1 hour" are 30 and 60, inactive_minutes null; and \
"10 + 30 minuten" with "Bereidingstijd: 10 minuten" and "Oventijd: 30 \
minuten" is 10 and 30, inactive_minutes null. A time a step names is none \
of these either.
- ingredients: each ingredient one line, as the paper's ingredient list \
shows it, its amount, unit and note included. The ingredients before the \
paper's first group heading go here.
- ingredient_groups: each group of ingredients the paper heads within its \
ingredient list, such as "Voor de saus", under its heading as the paper \
words it, with its ingredients. A heading that stands apart from the \
ingredient list, such as among the directions, is no group.
- steps: the preparation's steps in order, one paragraph each, without their \
numbers: as the paper parts them, and where the paper runs its preparation \
on as one block, that block split into its steps, each one stage of the \
work, such as making the sauce or serving the dish: the sentence or the few \
sentences of that stage together, not a paragraph for every short sentence. \
Directions printed as one long paragraph, as a printed recipe's often are, \
are such a block, never one step: split them into a paragraph for each \
stage, such as heating the oven, making the batter, baking or cooling. The \
paper's words are kept: nothing reworded, dropped or added.
- notes: each note written by hand on a printed recipe, from the top of the \
paper down: line, the card's line the note stands beside, worded as you give \
it in the other parts, or null for a note beside no line of the recipe; and \
note, the note as written. Empty where the paper has no notes.
- picture: the dish's picture, a photo or a drawing of the dish itself on \
one of the photos: photo, that photo's place among them, counting from 0; \
and left, top, right and bottom, the box around the dish's picture in that \
photo's pixels, counted from its top left corner, holding the whole picture \
and as little else as may be. Null where no photo shows the dish.
- list: the list of the recipe book the recipe fits best, among the lists the \
schema names, by what the recipe is: its course, its main ingredient, its \
kind of dish. Always exactly one, even where none fits perfectly.
"""


class _Answer(Recipe):
    """The model's answer: the recipe, its tips left off, its picture and its list."""

    picture: str | None
    list: str


class _Note(BaseModel):
    """A note written on a printed recipe, beside a line of its card or none."""

    model_config = ConfigDict(extra="forbid")

    line: str | None
    note: str


class _Box(BaseModel):
    """The dish's picture as the model names it: a photo, and a box in its pixels."""

    model_config = ConfigDict(extra="forbid")

    photo: int
    left: int
    top: int
    right: int
    bottom: int


class _PhotosAnswer(Recipe):
    """The model's answer from photos: the recipe, its notes, its picture and its list."""

    notes: list[_Note]
    picture: _Box | None
    list: str


class DraftFromPageTask(BaseTask):
    """Writes the draft of a page's card; its result is a ``DraftSchema``."""

    def __init__(self, draft_service: "DraftService") -> None:
        super().__init__()
        self.draft_service = draft_service

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        return self.draft_service.draft_from_page(kwargs["link"], kwargs["html"])


class DraftFromPhotosTask(BaseTask):
    """Writes the draft of a paper recipe's card; its result is a ``DraftFromPhotosSchema``.

    The photos are in its arguments alone, never in the task, which the task
    service keeps once it has run.
    """

    def __init__(self, draft_service: "DraftService") -> None:
        super().__init__()
        self.draft_service = draft_service

    def execute(self, progress_handle: ProgressHandle, **kwargs: Any) -> BaseModel:
        return self.draft_service.draft_from_photos(kwargs["photos"])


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
        self._require_settings()
        return self.task_service.start_task(
            DraftFromPageTask(self), caller_subject=caller_subject, link=link, html=html
        )

    def start_draft_from_photos(
        self, photos: list[bytes], caller_subject: str | None
    ) -> TaskStartResponse:
        """Start the task that writes the draft of the card of a paper recipe.

        photos are the recipe's pages, each a JPEG, in their order.

        Raises:
            ValidationException: If a photo is not a whole JPEG
            NotConfiguredException: If OpenAI's key, or Trello's key, token or
                board, is not set
        """
        photo_sizes(photos)
        self._require_settings()
        return self.task_service.start_task(
            DraftFromPhotosTask(self), caller_subject=caller_subject, photos=photos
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

    def draft_from_photos(self, photos: list[bytes]) -> DraftFromPhotosSchema:
        """The draft of the card of the paper recipe photos shows, in their order.

        Raises:
            ValidationException: If a photo is not a whole JPEG
            ExternalServiceException: If Trello or OpenAI cannot be reached or
                refuses, or the model answers no draft
        """
        sizes = photo_sizes(photos)
        lists = self.trello_service.board_lists()
        answer = self.openai_service.answer(
            _OPERATION,
            _PHOTOS_INSTRUCTIONS,
            f"The recipe's {len(photos)} photos follow, in their order.",
            "recipe_card",
            photos_answer_schema(lists),
            [
                (photo_caption(place, size), photo)
                for place, (size, photo) in enumerate(zip(sizes, photos, strict=True))
            ],
        )
        return read_photos_answer(answer, sizes, lists)

    def _require_settings(self) -> None:
        """Raise NotConfiguredException unless OpenAI and Trello are set up."""
        missing = (
            self.openai_service.missing_settings()
            + self.trello_service.missing_settings()
        )
        if missing:
            raise NotConfiguredException(_OPERATION, missing)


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


def photos_answer_schema(lists: list[str]) -> dict[str, Any]:
    """The JSON schema the model answers photos by: the parts, the notes, the picture and a list."""
    schema = _PhotosAnswer.model_json_schema()
    schema["properties"]["list"]["enum"] = lists
    return schema


def photo_sizes(photos: list[bytes]) -> list[tuple[int, int]]:
    """Each photo's width and height, in its pixels as sent.

    Raises:
        ValidationException: If a photo is not a whole JPEG
    """
    return [
        require_jpeg(photo, f"Photo {place}").size for place, photo in enumerate(photos)
    ]


def photo_caption(place: int, size: tuple[int, int]) -> str:
    """What the model reads before the photo at place among those sent."""
    width, height = size
    return f"Photo {place}, {width} pixels wide and {height} pixels high:"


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
    # A page's card has no notes: the page's tips are left off it
    parts = RecipeParts(**drafted.model_dump(exclude={"picture", "list"}), notes=[])
    return DraftSchema(
        title=parts.title,
        description=write_description(parts),
        list=drafted.list,
        picture=(
            None if drafted.picture is None else _picture_link(link, drafted.picture)
        ),
    )


def read_photos_answer(
    answer: str, sizes: list[tuple[int, int]], lists: list[str]
) -> DraftFromPhotosSchema:
    """The draft the model's answer holds, for photos of the sizes given.

    The picture's box is kept inside its photo.

    Raises:
        ExternalServiceException: If the answer is not a draft by the schema,
            on one of the lists, with a picture on one of the photos and a box
            that holds at least one of its pixels each way
    """
    try:
        drafted = _PhotosAnswer.model_validate_json(answer)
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
    notes = [
        note.note if note.line is None else f"{note.line}: {note.note}"
        for note in drafted.notes
    ]
    parts = RecipeParts(
        **drafted.model_dump(exclude={"notes", "picture", "list"}), notes=notes
    )
    return DraftFromPhotosSchema(
        title=parts.title,
        description=write_description(parts),
        list=drafted.list,
        picture=None if drafted.picture is None else _on_photo(drafted.picture, sizes),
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


def _on_photo(box: _Box, sizes: list[tuple[int, int]]) -> PhotoPictureSchema:
    """The picture the model boxed, its box kept inside its photo."""
    if not 0 <= box.photo < len(sizes):
        raise ExternalServiceException(
            _OPERATION,
            f"OpenAI named photo {box.photo} for the picture, of {len(sizes)} sent",
        )
    width, height = sizes[box.photo]
    left, top = max(box.left, 0), max(box.top, 0)
    right, bottom = min(box.right, width), min(box.bottom, height)
    if right <= left or bottom <= top:
        raise ExternalServiceException(
            _OPERATION,
            f"OpenAI named a box with no pixels in photo {box.photo}, "
            f"{width} by {height}: {box.left}, {box.top}, {box.right}, {box.bottom}",
        )
    return PhotoPictureSchema(
        photo=box.photo,
        box=PhotoBoxSchema(left=left, top=top, right=right, bottom=bottom),
    )
