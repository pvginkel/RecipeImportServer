"""The check's comparison: what it holds a draft to, and the steps' bar.

A translated card is compared here only where the grader has no line to judge,
so that no test calls OpenAI: its title, its course, servings and times, and
its notes, which it compares as a Dutch card's. Its graded lines are
``test_grader.py``'s, a live test.
"""

from itertools import permutations
from pathlib import Path

import pytest

from app.services.container import ServiceContainer
from app.services.recipe_card import IngredientGroup, RecipeParts
from comparison import (
    BOX_BAR,
    STEPS_BAR,
    amounts,
    box_overlap,
    differences,
    in_dutch,
    photo_picture_differences,
    steps_similarity,
    translated_recipe_differences,
)
from grader import Grader
from kept_cards import KeptCard, PhotoPicture, kept_card_paths

_PARTS = RecipeParts(
    title="Soep van de dag",
    course="Voorgerecht",
    servings=2,
    time_minutes=50,
    preparation_minutes=20,
    inactive_minutes=None,
    cooking_minutes=30,
    ingredients=["1 ui", "½ liter bouillon"],
    ingredient_groups=[
        IngredientGroup(heading="Voor de croutons", ingredients=["1 snee brood"])
    ],
    steps=["Snipper de ui en fruit hem glazig.", "Kook de soep in tien minuten."],
    notes=["minder zout", "1 ui: of 2 sjalotjes"],
)
_PICTURE = "https://pictures.example.com/soep.jpg"


class TestDifferences:
    def test_finds_none_in_the_same_card(self) -> None:
        assert differences(_PARTS, _PICTURE, _PARTS, _PICTURE) == []

    def test_takes_an_ingredient_line_after_normalising_its_spaces(self) -> None:
        draft = _PARTS.model_copy(
            update={"ingredients": ["1  ui ", "½ liter\tbouillon"]}
        )

        assert differences(_PARTS, _PICTURE, draft, _PICTURE) == []

    def test_takes_steps_worded_closely(self) -> None:
        draft = _PARTS.model_copy(
            update={
                "steps": [
                    "Snipper de ui en fruit hem glazig.",
                    "Kook de soep in 10 minuten.",
                ]
            }
        )

        assert differences(_PARTS, _PICTURE, draft, _PICTURE) == []

    def test_takes_steps_parted_otherwise(self) -> None:
        draft = _PARTS.model_copy(
            update={
                "steps": [
                    "Snipper de ui",
                    "en fruit hem glazig.",
                    "Kook de soep in tien minuten.",
                ]
            }
        )

        assert differences(_PARTS, _PICTURE, draft, _PICTURE) == []

    def test_takes_steps_in_one_paragraph_where_the_kept_cards_are(self) -> None:
        kept = _PARTS.model_copy(update={"steps": [" ".join(_PARTS.steps)]})

        assert differences(kept, _PICTURE, kept, _PICTURE) == []

    def test_names_steps_run_on_as_one_paragraph(self) -> None:
        draft = _PARTS.model_copy(update={"steps": [" ".join(_PARTS.steps)]})

        found = differences(_PARTS, _PICTURE, draft, _PICTURE)

        assert [(d.field, d.kept, d.draft) for d in found] == [
            ("steps' paragraphs", 2, 1)
        ]

    @pytest.mark.parametrize(
        ("update", "field"),
        [
            pytest.param({"title": "Soep"}, "title", id="title"),
            pytest.param({"course": "Hoofdgerecht"}, "course", id="course"),
            pytest.param({"servings": 4}, "servings", id="servings"),
            pytest.param({"time_minutes": None}, "time", id="time"),
            pytest.param(
                {"preparation_minutes": 25}, "preparation time", id="preparation time"
            ),
            pytest.param({"inactive_minutes": 60}, "inactive time", id="inactive time"),
            pytest.param({"cooking_minutes": None}, "cooking time", id="cooking time"),
            pytest.param(
                {"ingredients": ["1 ui", "½ liter groentebouillon"]},
                "ingredients",
                id="an ingredient line",
            ),
            pytest.param(
                {"ingredient_groups": []}, "ingredient groups", id="a group missing"
            ),
            pytest.param(
                {
                    "ingredient_groups": [
                        IngredientGroup(
                            heading="Voor de croutons", ingredients=["2 sneden brood"]
                        )
                    ]
                },
                "ingredients under 'Voor de croutons'",
                id="a group's line",
            ),
            pytest.param({"notes": []}, "notes", id="the notes missing"),
        ],
    )
    def test_names_a_field_held_exactly(
        self, update: dict[str, object], field: str
    ) -> None:
        draft = _PARTS.model_copy(update=update)

        found = differences(_PARTS, _PICTURE, draft, _PICTURE)

        assert [difference.field for difference in found] == [field]

    def test_takes_notes_worded_and_counted_otherwise(self) -> None:
        draft = _PARTS.model_copy(update={"notes": ["Minder zout."]})

        assert differences(_PARTS, _PICTURE, draft, _PICTURE) == []

    def test_names_notes_where_the_kept_card_has_none(self) -> None:
        kept = _PARTS.model_copy(update={"notes": []})

        found = differences(kept, _PICTURE, _PARTS, _PICTURE)

        assert [(d.field, d.kept, d.draft) for d in found] == [
            ("notes", [], _PARTS.notes)
        ]

    def test_names_another_picture(self) -> None:
        found = differences(_PARTS, _PICTURE, _PARTS, None)

        assert [(d.field, d.kept, d.draft) for d in found] == [
            ("picture", _PICTURE, None)
        ]

    def test_names_steps_under_the_bar(self) -> None:
        steps = ["Bak de taart goudbruin.", "Laat hem afkoelen."]
        draft = _PARTS.model_copy(update={"steps": steps})

        found = differences(_PARTS, _PICTURE, draft, _PICTURE)

        assert len(found) == 1
        assert found[0].field.startswith("steps, similarity ")
        assert found[0].draft == steps


# A translated card with no ingredient line or group: no line for the grader
_UNGRADED = _PARTS.model_copy(
    update={"title": "Soup of the day", "ingredients": [], "ingredient_groups": []}
)


@pytest.fixture
def grader(container: ServiceContainer) -> Grader:
    """The grader, on the app's OpenAI service, which a run without a live test gives no key."""
    return Grader(container.openai_service())


class TestTranslatedRecipeDifferences:
    def test_finds_none_in_the_same_card(self, grader: Grader) -> None:
        assert translated_recipe_differences(_UNGRADED, _UNGRADED, grader) == []

    @pytest.mark.parametrize(
        ("update", "field"),
        [
            pytest.param(
                {"title": "Soep van de dag"}, "title", id="a title translated"
            ),
            pytest.param({"time_minutes": 60}, "time", id="time"),
            pytest.param({"inactive_minutes": 10}, "inactive time", id="inactive time"),
            pytest.param({"notes": []}, "notes", id="the notes missing"),
        ],
    )
    def test_names_a_field_held_exactly(
        self, grader: Grader, update: dict[str, object], field: str
    ) -> None:
        draft = _UNGRADED.model_copy(update=update)

        found = translated_recipe_differences(_UNGRADED, draft, grader)

        assert [difference.field for difference in found] == [field]


_BOX = PhotoPicture(photo=0, left=100, top=100, right=300, bottom=200)


class TestPhotoPictureDifferences:
    def test_finds_none_in_the_same_picture(self) -> None:
        assert photo_picture_differences(_BOX, _BOX) == []

    def test_finds_none_without_a_picture_in_either(self) -> None:
        assert photo_picture_differences(None, None) == []

    def test_takes_a_box_overlapping_the_kept_one_at_the_bar(self) -> None:
        # Shifted by half its width: a third of the pixels either holds
        draft = PhotoPicture(photo=0, left=200, top=100, right=400, bottom=200)

        assert box_overlap(_BOX, draft) == pytest.approx(1 / 3)
        assert BOX_BAR <= 1 / 3
        assert photo_picture_differences(_BOX, draft) == []

    @pytest.mark.parametrize(
        ("draft", "field"),
        [
            pytest.param(None, "picture", id="none"),
            pytest.param(
                PhotoPicture(photo=1, left=100, top=100, right=300, bottom=200),
                "picture",
                id="another photo",
            ),
            pytest.param(
                PhotoPicture(photo=0, left=250, top=100, right=450, bottom=200),
                "picture's box, overlap 0.14 under 0.3",
                id="a box overlapping too little",
            ),
            pytest.param(
                PhotoPicture(photo=0, left=300, top=100, right=500, bottom=200),
                "picture's box, overlap 0.00 under 0.3",
                id="a box beside it",
            ),
        ],
    )
    def test_names_another_picture(
        self, draft: PhotoPicture | None, field: str
    ) -> None:
        found = photo_picture_differences(_BOX, draft)

        assert [(d.field, d.kept, d.draft) for d in found] == [(field, _BOX, draft)]

    def test_names_a_picture_where_the_kept_card_has_none(self) -> None:
        found = photo_picture_differences(None, _BOX)

        assert [(d.field, d.kept, d.draft) for d in found] == [("picture", None, _BOX)]


class TestStepsBar:
    @pytest.mark.parametrize(
        ("kept", "other"),
        list(permutations(kept_card_paths(), 2)),
        ids=lambda path: path.stem,
    )
    def test_another_kept_cards_steps_fail_the_bar(
        self, kept: Path, other: Path
    ) -> None:
        similarity = steps_similarity(
            KeptCard.read(kept).parts.steps, KeptCard.read(other).parts.steps
        )

        assert similarity < STEPS_BAR

    def test_the_same_steps_are_1(self) -> None:
        assert steps_similarity(_PARTS.steps, _PARTS.steps) == 1


class TestAmounts:
    @pytest.mark.parametrize(
        ("line", "found"),
        [
            ("25 gram boter, plus extra om in te vetten", ["25"]),
            ("1½ eetlepel olie", ["1½"]),
            ("½ liter bouillon", ["½"]),
            ("2,5 dl room", ["2,5"]),
            ("2-3 teentjes knoflook (25 gram)", ["2", "3", "25"]),
            ("Nootmuskaat, naar smaak", []),
        ],
    )
    def test_are_the_lines_numbers_in_their_order(
        self, line: str, found: list[str]
    ) -> None:
        assert amounts(line) == found


class TestInDutch:
    @pytest.mark.parametrize(
        ("html", "dutch"),
        [
            ('<html lang="nl" class="page">', True),
            ("<html data-theme=light lang=nl-NL>", True),
            ('<html class="no-js" lang="en-GB">', False),
            ('<html xml:lang="de">', False),
        ],
    )
    def test_is_judged_by_the_html_lang(self, html: str, dutch: bool) -> None:
        assert in_dutch(f"<!DOCTYPE html>{html}<head></head></html>") is dutch

    def test_refuses_a_page_that_names_no_language(self) -> None:
        with pytest.raises(ValueError, match="names no language"):
            in_dutch("<html><body lang='nl'></body></html>")
