"""A translated page's comparison, the grader's verdicts among it, on the real OpenAI.

The recipe is written for the tests: the kept card's translation of an
English page, and another translation of it worded otherwise, as a second
draft of that page is.
"""

import pytest

from app.services.container import ServiceContainer
from app.services.recipe_card import IngredientGroup, RecipeParts, Tip
from comparison import translated_differences
from grader import Grader

# It calls OpenAI: only golden-live runs it (pytest.ini)
pytestmark = pytest.mark.live

_STEPS = [
    "Verwarm de oven voor op 180°C en vet een cakevorm in met boter.",
    "Klop de boter en de suiker licht en luchtig, en klop de eieren er een voor "
    "een door. Roer de bananen erdoor.",
    "Spatel het meel, het bakpoeder en de melk erdoor, schep het beslag in de "
    "vorm en bak het brood in 1 uur gaar.",
]
_KEPT = RecipeParts(
    title="Bananenbrood met citroenglazuur",
    course="Nagerecht",
    servings=8,
    time_minutes=75,
    ingredients=[
        "100 gram zachte boter, plus extra om in te vetten",
        "175 gram lichtbruine basterdsuiker",
        "2 grote eieren, losgeklopt",
        "3 rijpe bananen, geprakt",
        "225 gram zelfrijzend bakmeel",
        "1 theelepel bakpoeder",
        "2 eetlepels melk",
    ],
    ingredient_groups=[
        IngredientGroup(
            heading="Voor het glazuur",
            ingredients=["50 gram poedersuiker", "1 eetlepel citroensap"],
        )
    ],
    steps=_STEPS,
    tips=[
        Tip(
            heading="Van tevoren maken",
            paragraphs=["In een luchtdichte trommel blijft het brood drie dagen goed."],
        )
    ],
)
_RETRANSLATED = _KEPT.model_copy(
    update={
        "title": "Bananenbrood met een glazuur van citroen",
        "ingredients": [
            "100 gram boter, zacht, plus wat extra om in te vetten",
            "175 gram lichte basterdsuiker",
            "2 grote eieren, geklutst",
            "3 rijpe bananen, fijngeprakt",
            "225 gram zelfrijzend meel",
            "1 theelepel bakpoeder",
            "2 eetlepels melk",
        ],
        "ingredient_groups": [
            IngredientGroup(
                heading="Glazuur",
                ingredients=["50 gram poedersuiker", "1 eetlepel vers citroensap"],
            )
        ],
        "tips": [
            Tip(
                heading="Vooruit werken",
                paragraphs=[
                    "Het brood blijft tot drie dagen goed in een goed afgesloten "
                    "trommel."
                ],
            )
        ],
    }
)
_PICTURE = "https://pictures.example.com/bananenbrood.jpg"


@pytest.fixture
def grader(container: ServiceContainer) -> Grader:
    """The grader, on the app's OpenAI service: its model setting and its key."""
    return Grader(container.openai_service())


class TestTranslatedDifferences:
    def test_takes_another_translations_wording(self, grader: Grader) -> None:
        found = translated_differences(_KEPT, _PICTURE, _RETRANSLATED, _PICTURE, grader)

        assert found == []

    def test_fails_a_card_with_one_ingredient_swapped(self, grader: Grader) -> None:
        ingredients = list(_RETRANSLATED.ingredients)
        ingredients[6] = "2 eetlepels rum"
        draft = _RETRANSLATED.model_copy(update={"ingredients": ingredients})

        found = translated_differences(_KEPT, _PICTURE, draft, _PICTURE, grader)

        assert len(found) == 1, "\n".join(str(difference) for difference in found)
        assert found[0].field.startswith(
            "ingredients, line 7, not the same ingredient: "
        )
        assert (found[0].kept, found[0].draft) == (
            "2 eetlepels melk",
            "2 eetlepels rum",
        )

    def test_fails_a_card_with_another_dishs_title(self, grader: Grader) -> None:
        draft = _RETRANSLATED.model_copy(
            update={"title": "Bananenpannenkoekjes met citroenglazuur"}
        )

        found = translated_differences(_KEPT, _PICTURE, draft, _PICTURE, grader)

        assert len(found) == 1, "\n".join(str(difference) for difference in found)
        assert found[0].field.startswith("title, not the same dish: ")
        assert (found[0].kept, found[0].draft) == (
            "Bananenbrood met citroenglazuur",
            "Bananenpannenkoekjes met citroenglazuur",
        )

    def test_names_another_amount_of_the_same_ingredient(self, grader: Grader) -> None:
        ingredients = list(_RETRANSLATED.ingredients)
        ingredients[3] = "4 rijpe bananen, fijngeprakt"
        draft = _RETRANSLATED.model_copy(update={"ingredients": ingredients})

        found = translated_differences(_KEPT, _PICTURE, draft, _PICTURE, grader)

        assert [(d.field, d.kept, d.draft) for d in found] == [
            ("ingredients, line 4, its amounts", ["3"], ["4"])
        ]

    def test_names_steps_run_on_as_one_paragraph(self, grader: Grader) -> None:
        draft = _RETRANSLATED.model_copy(update={"steps": [" ".join(_STEPS)]})

        found = translated_differences(_KEPT, _PICTURE, draft, _PICTURE, grader)

        assert [(d.field, d.kept, d.draft) for d in found] == [
            ("steps' paragraphs", 3, 1)
        ]

    def test_names_a_line_missing_with_both_lists(self, grader: Grader) -> None:
        draft = _RETRANSLATED.model_copy(
            update={"ingredients": _RETRANSLATED.ingredients[:5]}
        )

        found = translated_differences(_KEPT, _PICTURE, draft, _PICTURE, grader)

        assert [(d.field, d.kept, d.draft) for d in found] == [
            ("ingredients", _KEPT.ingredients, _RETRANSLATED.ingredients[:5])
        ]
