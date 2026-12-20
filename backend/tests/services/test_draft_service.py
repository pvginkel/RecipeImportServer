"""Tests of the draft service that need no OpenAI or Trello.

The strip, the schemas the model answers by and the reading of its answers are
tested on pages, photos and answers written for the tests; the service
refusing without its settings, on the service itself. What OpenAI and Trello
answer is tested in the golden suite, on the golden pages, the paper recipes
and the test board.
"""

import io
import json
from typing import Any

import pytest
from PIL import Image

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException, ValidationException
from app.services.draft_service import (
    DraftFromPhotosTask,
    DraftService,
    answer_schema,
    photo_caption,
    photo_sizes,
    photos_answer_schema,
    read_answer,
    read_photos_answer,
    strip_page,
)
from app.services.openai_service import OpenAIService
from app.services.trello_service import TrelloService

_LINK = "https://recepten.example.com/soep/tomatensoep"
_LISTS = ["Soep", "Vis", "Nagerechten"]

_JSON_LD = (
    '<script type="application/ld+json">'
    '{"@type":"Recipe","name":"Tomatensoep","image":["","/img/soep.jpg"]}'
    "</script>"
)


def _answer(**update: Any) -> dict[str, Any]:
    answer: dict[str, Any] = {
        "title": "Tomatensoep",
        "course": "voorgerecht",
        "servings": 4,
        "time_minutes": 30,
        "preparation_minutes": None,
        "inactive_minutes": None,
        "cooking_minutes": None,
        "ingredients": ["1 ui", "0.5 liter bouillon"],
        "ingredient_groups": [
            {"heading": "Benodigdheden", "ingredients": ["staafmixer"]}
        ],
        "steps": ["Snipper de ui.", "Kook de soep."],
        "picture": "https://recepten.example.com/img/soep.jpg",
        "list": "Soep",
    }
    answer.update(update)
    return answer


# Two photos as sent: the first upright, the second sideways
_SIZES = [(1500, 2000), (2000, 1500)]


def _photos_answer(**update: Any) -> dict[str, Any]:
    answer: dict[str, Any] = {
        "title": "Rijstpudding",
        "course": "Nagerecht",
        "servings": 6,
        "time_minutes": None,
        "preparation_minutes": None,
        "inactive_minutes": None,
        "cooking_minutes": None,
        "ingredients": ["100 g rijst", "0.5 liter melk"],
        "ingredient_groups": [],
        "steps": ["Kook de rijst in de melk.", "Laat de pudding afkoelen."],
        "notes": [],
        "picture": {"photo": 1, "left": 100, "top": 400, "right": 900, "bottom": 1000},
        "list": "Nagerechten",
    }
    answer.update(update)
    return answer


def _jpeg(size: tuple[int, int]) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", size, "white").save(data, "JPEG")
    return data.getvalue()


class TestStripPage:
    def test_removes_every_script_but_the_json_ld(self):
        page = (
            "<html><head>"
            '<script src="/app.js"></script>'
            "<script>window.tracking = '<b>';</script>"
            f"{_JSON_LD}"
            "<SCRIPT type='text/javascript'>var a = 1;</SCRIPT>"
            '<script type=\'application/ld+json\'>{"@type":"BreadcrumbList"}</script>'
            "</head><body><h1>Tomatensoep</h1></body></html>"
        )

        assert strip_page(page) == (
            "<html><head>"
            f"{_JSON_LD}"
            '<script type=\'application/ld+json\'>{"@type":"BreadcrumbList"}</script>'
            "</head><body><h1>Tomatensoep</h1></body></html>"
        )

    def test_removes_every_style(self):
        page = (
            "<head><style>h1 { color: red; }</style></head>"
            '<body><STYLE media="print">\nbody { margin: 0 }\n</STYLE><p>Soep</p></body>'
        )

        assert strip_page(page) == "<head></head><body><p>Soep</p></body>"

    def test_empties_each_svg(self):
        page = (
            '<button><svg viewBox="0 0 24 24"><path d="M0 0h24"></path></svg>Meer</button>'
            "<span><svg><g><svg><circle r='2'></circle></svg></g><title>x</title></svg></span>"
        )

        assert strip_page(page) == (
            "<button><svg></svg>Meer</button><span><svg></svg></span>"
        )

    def test_leaves_an_svg_that_holds_nothing(self):
        page = '<p><svg class="icon"/>Soep</p><svg></svg>'

        assert strip_page(page) == '<p><svg class="icon"/>Soep</p><svg></svg>'

    def test_keeps_the_rest_of_the_page(self):
        page = (
            '<!DOCTYPE html><html lang="nl"><head><title>Soep</title>'
            '<meta property="og:image" content="/img/soep.jpg">'
            f"{_JSON_LD}</head>"
            '<body><img src="/img/soep.jpg" alt="Soep"><ul><li>1 ui</li></ul>'
            "<!-- de stappen --><ol><li>Snipper de ui.</li></ol></body></html>"
        )

        assert strip_page(page) == page

    def test_an_svg_never_closed_holds_the_rest_of_the_page(self):
        assert strip_page("<p>Soep</p><svg><path></path><p>Meer</p>") == (
            "<p>Soep</p><svg></svg>"
        )


class TestAnswerSchema:
    def test_the_list_is_one_of_the_boards(self):
        schema = answer_schema(_LISTS)

        assert schema["properties"]["list"] == {
            "enum": _LISTS,
            "title": "List",
            "type": "string",
        }

    def test_every_field_is_required_and_no_other_allowed(self):
        schema = answer_schema(_LISTS)

        assert schema["required"] == [
            "title",
            "course",
            "servings",
            "time_minutes",
            "preparation_minutes",
            "inactive_minutes",
            "cooking_minutes",
            "ingredients",
            "ingredient_groups",
            "steps",
            "picture",
            "list",
        ]
        assert list(schema["properties"]) == schema["required"]
        assert schema["additionalProperties"] is False
        for definition in schema["$defs"].values():
            assert definition["required"] == list(definition["properties"])
            assert definition["additionalProperties"] is False

    def test_asks_for_no_tips_or_notes(self):
        schema = answer_schema(_LISTS)

        assert "tips" not in schema["properties"]
        assert "notes" not in schema["properties"]
        assert list(schema["$defs"]) == ["IngredientGroup"]

    def test_an_unknown_course_time_or_picture_is_null(self):
        properties = answer_schema(_LISTS)["properties"]

        for name in [
            "course",
            "time_minutes",
            "preparation_minutes",
            "inactive_minutes",
            "cooking_minutes",
            "picture",
        ]:
            assert {"type": "null"} in properties[name]["anyOf"]


class TestReadAnswer:
    def test_the_draft_is_the_parts_written_by_the_template(self):
        draft = read_answer(json.dumps(_answer()), _LINK, _LISTS)

        assert draft.title == "Tomatensoep"
        assert draft.list == "Soep"
        assert draft.picture == "https://recepten.example.com/img/soep.jpg"
        assert draft.description == (
            "Voorgerecht voor 4 personen ca. 30 min.\n\n"
            "# Ingrediënten\n\n"
            "* 1 ui.\n* ½ l bouillon.\n\n"
            "## Benodigdheden\n\n"
            "* Staafmixer.\n\n"
            "# Bereiden\n\n"
            "Snipper de ui.\n\nKook de soep."
        )

    def test_the_times_named_apart_are_in_the_first_line(self):
        answer = _answer(time_minutes=None, preparation_minutes=10, cooking_minutes=30)

        draft = read_answer(json.dumps(answer), _LINK, _LISTS)

        assert draft.description.startswith(
            "Voorgerecht voor 4 personen ca. 40 min "
            "(prepareren 10 min, bereiden 30 min).\n\n# Ingrediënten\n\n"
        )

    @pytest.mark.parametrize(
        "heading", ["Ingrediënten", "ingrediënten", " INGREDIËNTEN "]
    )
    def test_a_first_group_headed_as_the_cards_ingredients_is_its_ingredients(
        self, heading: str
    ):
        answer = _answer(
            ingredients=[],
            ingredient_groups=[
                {"heading": heading, "ingredients": ["1 ui", "0.5 liter bouillon"]},
                {"heading": "Benodigdheden", "ingredients": ["staafmixer"]},
            ],
        )

        draft = read_answer(json.dumps(answer), _LINK, _LISTS)

        assert draft.description == (
            "Voorgerecht voor 4 personen ca. 30 min.\n\n"
            "# Ingrediënten\n\n"
            "* 1 ui.\n* ½ l bouillon.\n\n"
            "## Benodigdheden\n\n"
            "* Staafmixer.\n\n"
            "# Bereiden\n\n"
            "Snipper de ui.\n\nKook de soep."
        )

    @pytest.mark.parametrize(
        ("ingredients", "groups"),
        [
            pytest.param(
                ["1 ui"],
                [{"heading": "Ingrediënten", "ingredients": ["0.5 liter bouillon"]}],
                id="an ingredient outside a group",
            ),
            pytest.param(
                [],
                [
                    {"heading": "Voor de soep", "ingredients": ["1 ui"]},
                    {"heading": "Ingrediënten", "ingredients": ["0.5 liter bouillon"]},
                ],
                id="not the first group",
            ),
        ],
    )
    def test_keeps_a_group_headed_as_the_cards_ingredients_otherwise(
        self, ingredients: list[str], groups: list[dict[str, Any]]
    ):
        answer = _answer(ingredients=ingredients, ingredient_groups=groups)

        draft = read_answer(json.dumps(answer), _LINK, _LISTS)

        assert "## Ingrediënten\n\n* ½ l bouillon." in draft.description

    def test_a_relative_picture_is_the_pages(self):
        draft = read_answer(
            json.dumps(_answer(picture="../img/soep.jpg")), _LINK, _LISTS
        )

        assert draft.picture == "https://recepten.example.com/img/soep.jpg"

    def test_a_draft_without_a_picture_has_none(self):
        draft = read_answer(json.dumps(_answer(picture=None)), _LINK, _LISTS)

        assert draft.picture is None

    @pytest.mark.parametrize(
        "picture",
        ["", "data:image/png;base64,iVBORw0KGgo=", "mailto:soep@example.com"],
    )
    def test_refuses_a_picture_that_is_no_link(self, picture: str):
        with pytest.raises(ExternalServiceException) as raised:
            read_answer(json.dumps(_answer(picture=picture)), _LINK, _LISTS)

        assert raised.value.message == (
            "Cannot write the draft because external service failed: "
            f"OpenAI named a picture that is no link: {picture!r}"
        )

    def test_refuses_a_list_not_on_the_board(self):
        with pytest.raises(ExternalServiceException) as raised:
            read_answer(json.dumps(_answer(list="Pasta")), _LINK, _LISTS)

        assert raised.value.message == (
            "Cannot write the draft because external service failed: "
            "OpenAI picked 'Pasta', which is none of the board's lists"
        )

    @pytest.mark.parametrize(
        "answer",
        [
            pytest.param("", id="empty"),
            pytest.param("Ik kan dit recept niet lezen.", id="not JSON"),
            pytest.param(
                json.dumps(_answer(servings="vier")), id="servings not a number"
            ),
            pytest.param(
                json.dumps({k: v for k, v in _answer().items() if k != "steps"}),
                id="no steps",
            ),
            pytest.param(json.dumps(_answer(rating=4)), id="a field of its own"),
            pytest.param(
                json.dumps(
                    _answer(tips=[{"heading": "Variatie", "paragraphs": ["Met room."]}])
                ),
                id="tips",
            ),
            pytest.param(json.dumps(_answer(notes=["minder zout"])), id="notes"),
            pytest.param(
                json.dumps(
                    {k: v for k, v in _answer().items() if k != "inactive_minutes"}
                ),
                id="a time named apart missing",
            ),
        ],
    )
    def test_refuses_an_answer_not_by_the_schema(self, answer: str):
        with pytest.raises(ExternalServiceException) as raised:
            read_answer(answer, _LINK, _LISTS)

        assert raised.value.message.startswith(
            "Cannot write the draft because external service failed: "
            "OpenAI answered no draft by the schema:"
        )


class TestPhotosAnswerSchema:
    def test_the_list_is_one_of_the_boards(self):
        schema = photos_answer_schema(_LISTS)

        assert schema["properties"]["list"] == {
            "enum": _LISTS,
            "title": "List",
            "type": "string",
        }

    def test_every_field_is_required_and_no_other_allowed(self):
        schema = photos_answer_schema(_LISTS)

        assert schema["required"] == [
            "title",
            "course",
            "servings",
            "time_minutes",
            "preparation_minutes",
            "inactive_minutes",
            "cooking_minutes",
            "ingredients",
            "ingredient_groups",
            "steps",
            "notes",
            "picture",
            "list",
        ]
        assert list(schema["properties"]) == schema["required"]
        assert schema["additionalProperties"] is False
        for definition in schema["$defs"].values():
            assert definition["required"] == list(definition["properties"])
            assert definition["additionalProperties"] is False

    def test_the_picture_is_a_photo_and_a_box_or_null(self):
        schema = photos_answer_schema(_LISTS)

        assert list(schema["$defs"]["_Box"]["properties"]) == [
            "photo",
            "left",
            "top",
            "right",
            "bottom",
        ]
        assert {"type": "null"} in schema["properties"]["picture"]["anyOf"]

    def test_a_note_is_its_line_or_none_and_the_note(self):
        note = photos_answer_schema(_LISTS)["$defs"]["_Note"]

        assert list(note["properties"]) == ["line", "note"]
        assert {"type": "null"} in note["properties"]["line"]["anyOf"]

    def test_asks_for_no_tips(self):
        assert "tips" not in photos_answer_schema(_LISTS)["properties"]


class TestReadPhotosAnswer:
    def test_the_draft_is_the_parts_written_by_the_template(self):
        draft = read_photos_answer(json.dumps(_photos_answer()), _SIZES, _LISTS)

        assert draft.title == "Rijstpudding"
        assert draft.list == "Nagerechten"
        assert draft.description == (
            "Nagerecht voor 6 personen.\n\n"
            "# Ingrediënten\n\n"
            "* 100 g rijst.\n* ½ l melk.\n\n"
            "# Bereiden\n\n"
            "Kook de rijst in de melk.\n\nLaat de pudding afkoelen."
        )

    def test_the_picture_is_the_box_on_its_photo(self):
        draft = read_photos_answer(json.dumps(_photos_answer()), _SIZES, _LISTS)

        assert draft.model_dump()["picture"] == {
            "photo": 1,
            "box": {"left": 100, "top": 400, "right": 900, "bottom": 1000},
        }

    def test_a_draft_without_a_picture_has_none(self):
        answer = _photos_answer(picture=None)

        draft = read_photos_answer(json.dumps(answer), _SIZES, _LISTS)

        assert draft.picture is None

    @pytest.mark.parametrize(
        ("box", "kept"),
        [
            pytest.param(
                {"left": -5, "top": -1, "right": 2100, "bottom": 1600},
                {"left": 0, "top": 0, "right": 2000, "bottom": 1500},
                id="past every edge",
            ),
            pytest.param(
                {"left": 1990, "top": 10, "right": 2400, "bottom": 20},
                {"left": 1990, "top": 10, "right": 2000, "bottom": 20},
                id="partly outside",
            ),
        ],
    )
    def test_the_box_is_kept_inside_its_photo(
        self, box: dict[str, int], kept: dict[str, int]
    ):
        answer = _photos_answer(picture={"photo": 1, **box})

        draft = read_photos_answer(json.dumps(answer), _SIZES, _LISTS)

        assert draft.model_dump()["picture"] == {"photo": 1, "box": kept}

    @pytest.mark.parametrize("photo", [2, -1])
    def test_refuses_a_picture_on_a_photo_not_sent(self, photo: int):
        answer = _photos_answer(
            picture={"photo": photo, "left": 0, "top": 0, "right": 10, "bottom": 10}
        )

        with pytest.raises(ExternalServiceException) as raised:
            read_photos_answer(json.dumps(answer), _SIZES, _LISTS)

        assert raised.value.message == (
            "Cannot write the draft because external service failed: "
            f"OpenAI named photo {photo} for the picture, of 2 sent"
        )

    @pytest.mark.parametrize(
        "box",
        [
            pytest.param((300, 100, 300, 200), id="no width"),
            pytest.param((300, 200, 400, 100), id="bottom above top"),
            pytest.param((2000, 100, 2100, 200), id="right of the photo"),
            pytest.param((100, -50, 200, 0), id="above the photo"),
        ],
    )
    def test_refuses_a_box_with_no_pixels_in_its_photo(
        self, box: tuple[int, int, int, int]
    ):
        left, top, right, bottom = box
        answer = _photos_answer(
            picture={
                "photo": 1,
                "left": left,
                "top": top,
                "right": right,
                "bottom": bottom,
            }
        )

        with pytest.raises(ExternalServiceException) as raised:
            read_photos_answer(json.dumps(answer), _SIZES, _LISTS)

        assert raised.value.message == (
            "Cannot write the draft because external service failed: "
            "OpenAI named a box with no pixels in photo 1, 2000 by 1500: "
            f"{left}, {top}, {right}, {bottom}"
        )

    def test_the_notes_are_bullets_under_aantekeningen_after_an_alert(self):
        answer = _photos_answer(
            notes=[
                {"line": None, "note": "pan niet te heet"},
                {"line": "100 g rijst", "note": "of zilvervliesrijst"},
            ]
        )

        draft = read_photos_answer(json.dumps(answer), _SIZES, _LISTS)

        assert draft.description == (
            "Nagerecht voor 6 personen.\n\n"
            "Let op: lees de aantekeningen onderaan voordat je begint.\n\n"
            "# Ingrediënten\n\n"
            "* 100 g rijst.\n* ½ l melk.\n\n"
            "# Bereiden\n\n"
            "Kook de rijst in de melk.\n\nLaat de pudding afkoelen.\n\n"
            "# Aantekeningen\n\n"
            "* pan niet te heet\n"
            "* 100 g rijst: of zilvervliesrijst"
        )

    def test_the_times_named_apart_are_in_the_first_line(self):
        answer = _photos_answer(
            time_minutes=1535,
            preparation_minutes=35,
            inactive_minutes=1440,
            cooking_minutes=60,
        )

        draft = read_photos_answer(json.dumps(answer), _SIZES, _LISTS)

        assert draft.description.startswith(
            "Nagerecht voor 6 personen ca. 25 uur 35 min "
            "(prepareren 35 min, inactief 24 uur, bereiden 1 uur).\n\n"
            "# Ingrediënten\n\n"
        )

    def test_a_first_group_headed_as_the_cards_ingredients_is_its_ingredients(
        self,
    ):
        answer = _photos_answer(
            ingredients=[],
            ingredient_groups=[
                {"heading": "Ingrediënten", "ingredients": ["100 g rijst"]},
                {"heading": "Voor erbij", "ingredients": ["bessensap"]},
            ],
        )

        draft = read_photos_answer(json.dumps(answer), _SIZES, _LISTS)

        assert draft.description == (
            "Nagerecht voor 6 personen.\n\n"
            "# Ingrediënten\n\n"
            "* 100 g rijst.\n\n"
            "## Voor erbij\n\n"
            "* Bessensap.\n\n"
            "# Bereiden\n\n"
            "Kook de rijst in de melk.\n\nLaat de pudding afkoelen."
        )

    def test_refuses_a_list_not_on_the_board(self):
        with pytest.raises(ExternalServiceException) as raised:
            read_photos_answer(json.dumps(_photos_answer(list="Pasta")), _SIZES, _LISTS)

        assert raised.value.message == (
            "Cannot write the draft because external service failed: "
            "OpenAI picked 'Pasta', which is none of the board's lists"
        )

    @pytest.mark.parametrize(
        "answer",
        [
            pytest.param("", id="empty"),
            pytest.param("Ik kan deze foto's niet lezen.", id="not JSON"),
            pytest.param(
                json.dumps({k: v for k, v in _photos_answer().items() if k != "notes"}),
                id="no notes",
            ),
            pytest.param(
                json.dumps(_photos_answer(picture={"photo": 0, "left": 1})),
                id="a box without its edges",
            ),
            pytest.param(
                json.dumps(_photos_answer(picture="https://example.com/taart.jpg")),
                id="a link for a picture",
            ),
            pytest.param(
                json.dumps(_photos_answer(notes=[{"note": "minder"}])),
                id="a note without its line",
            ),
        ],
    )
    def test_refuses_an_answer_not_by_the_schema(self, answer: str):
        with pytest.raises(ExternalServiceException) as raised:
            read_photos_answer(answer, _SIZES, _LISTS)

        assert raised.value.message.startswith(
            "Cannot write the draft because external service failed: "
            "OpenAI answered no draft by the schema:"
        )


class TestPhotoSizes:
    def test_each_photos_width_and_height_as_sent(self):
        assert photo_sizes([_jpeg((30, 40)), _jpeg((50, 20))]) == [(30, 40), (50, 20)]

    def test_refuses_a_photo_that_is_not_a_jpeg_naming_its_place(self):
        png = io.BytesIO()
        Image.new("RGB", (30, 40)).save(png, "PNG")

        with pytest.raises(ValidationException) as raised:
            photo_sizes([_jpeg((30, 40)), png.getvalue()])

        assert raised.value.message == "Photo 1 is not a JPEG: it is a PNG file"


class TestPhotoCaption:
    def test_names_the_photos_place_and_its_size(self):
        assert photo_caption(2, (1500, 2000)) == (
            "Photo 2, 1500 pixels wide and 2000 pixels high:"
        )


class TestDraftFromPhotosTask:
    def test_the_task_holds_no_photo(self, container):
        task = DraftFromPhotosTask(container.draft_service())

        assert set(vars(task)) == {"_cancelled", "draft_service"}


_UNCONFIGURED = [
    pytest.param(
        {},
        "OPENAI_API_KEY, TRELLO_API_KEY, TRELLO_TOKEN and TRELLO_BOARD_ID are",
        id="none",
    ),
    pytest.param(
        {"api_key": "a key", "token": "a token", "board_id": "a board"},
        "OPENAI_API_KEY is",
        id="no OpenAI key",
    ),
    pytest.param(
        {"openai_api_key": "a key", "api_key": "a key", "token": "a token"},
        "TRELLO_BOARD_ID is",
        id="no board",
    ),
    pytest.param(
        {"openai_api_key": "a key", "board_id": "a board"},
        "TRELLO_API_KEY and TRELLO_TOKEN are",
        id="no Trello key or token",
    ),
]


def _service(container, given: dict[str, str]) -> DraftService:
    health_service = container.health_service()
    return DraftService(
        openai_service=OpenAIService(
            api_key=given.get("openai_api_key"),
            model="gpt-6-luna",
            photos_model="gpt-6.3-astra",
            health_service=health_service,
        ),
        trello_service=TrelloService(
            api_key=given.get("api_key"),
            token=given.get("token"),
            board_id=given.get("board_id"),
            health_service=health_service,
        ),
        task_service=container.task_service(),
    )


class TestDraftService:
    @pytest.mark.parametrize(("given", "missing"), _UNCONFIGURED)
    def test_start_refuses_naming_what_is_missing(
        self, container, given: dict[str, str], missing: str
    ):
        service = _service(container, given)

        with pytest.raises(NotConfiguredException) as raised:
            service.start_draft_from_page(_LINK, "<html></html>", "test-user")

        assert raised.value.message == (
            f"Cannot write the draft because {missing} not set"
        )
        assert raised.value.error_code == "NOT_CONFIGURED"

    @pytest.mark.parametrize(("given", "missing"), _UNCONFIGURED)
    def test_start_from_photos_refuses_naming_what_is_missing(
        self, container, given: dict[str, str], missing: str
    ):
        service = _service(container, given)

        with pytest.raises(NotConfiguredException) as raised:
            service.start_draft_from_photos([_jpeg((30, 40))], "test-user")

        assert raised.value.message == (
            f"Cannot write the draft because {missing} not set"
        )

    def test_start_from_photos_refuses_a_photo_that_is_not_a_jpeg_first(
        self, container
    ):
        service = _service(container, {})

        with pytest.raises(ValidationException) as raised:
            service.start_draft_from_photos([b"<h1>Taart</h1>"], "test-user")

        assert raised.value.message.startswith("Photo 0 is not a JPEG: ")
