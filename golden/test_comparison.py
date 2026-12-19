"""The check's comparison: what it holds a draft to, and the steps' bar."""

from itertools import permutations
from pathlib import Path

import pytest

from app.services.recipe_card import IngredientGroup, RecipeParts, Tip
from comparison import STEPS_BAR, differences, steps_similarity
from kept_cards import KeptCard, kept_card_paths

_PARTS = RecipeParts(
    title="Soep van de dag",
    course="Voorgerecht",
    servings=2,
    time_minutes=20,
    ingredients=["1 ui", "½ liter bouillon"],
    ingredient_groups=[
        IngredientGroup(heading="Voor de croutons", ingredients=["1 snee brood"])
    ],
    steps=["Snipper de ui en fruit hem glazig.", "Kook de soep in tien minuten."],
    tips=[Tip(heading="Variatie", paragraphs=["Met room."])],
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
                    "Snipper de ui en fruit hem glazig. Kook de soep in 10 minuten."
                ]
            }
        )

        assert differences(_PARTS, _PICTURE, draft, _PICTURE) == []

    @pytest.mark.parametrize(
        ("update", "field"),
        [
            pytest.param({"title": "Soep"}, "title", id="title"),
            pytest.param({"course": "Hoofdgerecht"}, "course", id="course"),
            pytest.param({"servings": 4}, "servings", id="servings"),
            pytest.param({"time_minutes": None}, "time", id="time"),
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
            pytest.param({"tips": []}, "tips", id="a tip missing"),
        ],
    )
    def test_names_a_field_held_exactly(
        self, update: dict[str, object], field: str
    ) -> None:
        draft = _PARTS.model_copy(update=update)

        found = differences(_PARTS, _PICTURE, draft, _PICTURE)

        assert [difference.field for difference in found] == [field]

    def test_names_another_picture(self) -> None:
        found = differences(_PARTS, _PICTURE, _PARTS, None)

        assert [(d.field, d.kept, d.draft) for d in found] == [
            ("picture", _PICTURE, None)
        ]

    def test_names_steps_under_the_bar(self) -> None:
        draft = _PARTS.model_copy(update={"steps": ["Bak de taart goudbruin."]})

        found = differences(_PARTS, _PICTURE, draft, _PICTURE)

        assert len(found) == 1
        assert found[0].field.startswith("steps, similarity ")
        assert found[0].draft == ["Bak de taart goudbruin."]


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
