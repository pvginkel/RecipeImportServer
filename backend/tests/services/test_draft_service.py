"""Tests of the draft service that need no OpenAI or Trello.

The strip, the schema the model answers by and the reading of its answer are
tested on pages and answers written for the tests; the service refusing
without its settings, on the service itself. What OpenAI and Trello answer is
tested in the golden suite, on the golden pages and the test board.
"""

import json
from typing import Any

import pytest

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException
from app.services.draft_service import (
    DraftService,
    answer_schema,
    read_answer,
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

    def test_asks_for_no_tips(self):
        schema = answer_schema(_LISTS)

        assert "tips" not in schema["properties"]
        assert list(schema["$defs"]) == ["IngredientGroup"]

    def test_an_unknown_course_time_or_picture_is_null(self):
        properties = answer_schema(_LISTS)["properties"]

        for name in ["course", "time_minutes", "picture"]:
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
        ],
    )
    def test_refuses_an_answer_not_by_the_schema(self, answer: str):
        with pytest.raises(ExternalServiceException) as raised:
            read_answer(answer, _LINK, _LISTS)

        assert raised.value.message.startswith(
            "Cannot write the draft because external service failed: "
            "OpenAI answered no draft by the schema:"
        )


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


class TestDraftService:
    @pytest.mark.parametrize(("given", "missing"), _UNCONFIGURED)
    def test_start_refuses_naming_what_is_missing(
        self, container, given: dict[str, str], missing: str
    ):
        health_service = container.health_service()
        service = DraftService(
            openai_service=OpenAIService(
                api_key=given.get("openai_api_key"),
                model="gpt-6-luna",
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

        with pytest.raises(NotConfiguredException) as raised:
            service.start_draft_from_page(_LINK, "<html></html>", "test-user")

        assert raised.value.message == (
            f"Cannot write the draft because {missing} not set"
        )
        assert raised.value.error_code == "NOT_CONFIGURED"
