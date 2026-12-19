"""Tests of the template that writes a card's description, on recipes written for them.

That it writes today's cards again, byte for byte, is tested in the golden
suite, on the kept cards.
"""

import pytest

from app.services.recipe_card import (
    IngredientGroup,
    RecipeParts,
    Tip,
    write_description,
)


def _parts(**given) -> RecipeParts:
    """A recipe with one ingredient and one step, but for what is given."""
    parts = {
        "title": "Gebakken ei",
        "course": "Ontbijt",
        "servings": 2,
        "time_minutes": 10,
        "ingredients": ["2 eieren"],
        "ingredient_groups": [],
        "steps": ["Bak de eieren."],
        "tips": [],
    }
    return RecipeParts.model_validate(parts | given)


def _first_line(parts: RecipeParts) -> str:
    return write_description(parts).split("\n", 1)[0]


def _ingredient_lines(parts: RecipeParts) -> list[str]:
    return [
        line for line in write_description(parts).split("\n") if line.startswith("* ")
    ]


class TestWriteDescription:
    def test_writes_a_whole_recipe_in_todays_format(self):
        parts = RecipeParts(
            title="Pannenkoeken met appel",
            course="Lunch",
            servings=4,
            time_minutes=35,
            ingredients=["250 gram bloem", "2 eieren", "0.5 liter melk"],
            ingredient_groups=[
                IngredientGroup(
                    heading="Voor de vulling", ingredients=["2 appels", "kaneel"]
                ),
                IngredientGroup(heading="Benodigdheden", ingredients=["Koekenpan"]),
                IngredientGroup(
                    heading="Tijden",
                    ingredients=["Bereidingstijd: 15 minuten", "Baktijd: 20 minuten"],
                ),
            ],
            steps=[
                "Klop de bloem, de eieren en de melk tot een glad beslag.",
                "Bak de pannenkoeken met de appel in de koekenpan.",
            ],
            tips=[
                Tip(heading="Bereidingstip", paragraphs=["Laat het beslag rusten."]),
                Tip(
                    heading="Variatie",
                    paragraphs=["Vervang de appel door peer.", "Of door banaan."],
                ),
            ],
        )

        assert write_description(parts) == (
            "Lunch voor 4 personen ca. 35 min.\n"
            "\n"
            "# Ingrediënten\n"
            "\n"
            "* 250 g bloem.\n"
            "* 2 eieren.\n"
            "* ½ l melk.\n"
            "\n"
            "## Voor de vulling\n"
            "\n"
            "* 2 appels.\n"
            "* Kaneel.\n"
            "\n"
            "## Benodigdheden\n"
            "\n"
            "* Koekenpan.\n"
            "\n"
            "## Tijden\n"
            "\n"
            "* Bereidingstijd: 15 minuten.\n"
            "* Baktijd: 20 minuten.\n"
            "\n"
            "# Bereiden\n"
            "\n"
            "Klop de bloem, de eieren en de melk tot een glad beslag.\n"
            "\n"
            "Bak de pannenkoeken met de appel in de koekenpan.\n"
            "\n"
            "# Bereidingstip\n"
            "\n"
            "Laat het beslag rusten.\n"
            "\n"
            "# Variatie\n"
            "\n"
            "Vervang de appel door peer.\n"
            "\n"
            "Of door banaan."
        )

    def test_first_line_names_the_course_servings_and_time(self):
        parts = _parts(course="Nagerecht", servings=6, time_minutes=45)

        assert _first_line(parts) == "Nagerecht voor 6 personen ca. 45 min."

    def test_one_serving_is_one_persoon(self):
        assert _first_line(_parts(servings=1)) == "Ontbijt voor 1 persoon ca. 10 min."

    def test_drops_the_time_when_it_is_unknown(self):
        assert _first_line(_parts(time_minutes=None)) == "Ontbijt voor 2 personen."

    def test_course_is_hoofdgerecht_when_it_is_unknown(self):
        parts = _parts(course=None)

        assert _first_line(parts) == "Hoofdgerecht voor 2 personen ca. 10 min."

    def test_course_opens_on_a_capital(self):
        parts = _parts(course="bijgerecht")

        assert _first_line(parts) == "Bijgerecht voor 2 personen ca. 10 min."

    def test_an_ingredient_is_a_bullet_opening_on_a_capital_with_one_full_stop(self):
        parts = _parts(
            ingredients=["ui", "zout en peper...", "1 el. olie.", "Peterselie"]
        )

        assert _ingredient_lines(parts) == [
            "* Ui.",
            "* Zout en peper.",
            "* 1 el. olie.",
            "* Peterselie.",
        ]

    @pytest.mark.parametrize(
        ("amount", "written"),
        [
            ("0.5 bosje", "½ bosje"),
            ("0,25 liter", "¼ l"),
            ("0.75 theelepel", "¾ tl"),
            ("0.33 ui", "⅓ ui"),
            ("0.67 komkommer", "⅔ komkommer"),
            ("0.17 kool", "⅙ kool"),
            ("0.83 meloen", "⅚ meloen"),
            ("1,5 liter", "1½ l"),
            ("2.25 kilo", "2¼ kg"),
            ("1.5-2 eetlepels", "1½-2 el"),
            # No fraction stands for these decimals: they are kept
            ("0.125 gram", "0.125 g"),
            ("2.4 kilo", "2.4 kg"),
        ],
    )
    def test_writes_an_ingredients_decimals_as_fractions(
        self, amount: str, written: str
    ):
        parts = _parts(ingredients=[f"{amount} saffraan"])

        assert _ingredient_lines(parts) == [f"* {written} saffraan."]

    @pytest.mark.parametrize(
        ("ingredient", "written"),
        [
            ("500 gram bloem", "500 g bloem"),
            ("1 kilogram aardappels", "1 kg aardappels"),
            ("1 kilo aardappels (kruimig)", "1 kg aardappels (kruimig)"),
            ("350 milliliter melk", "350 ml melk"),
            ("1 liter druivensap", "1 l druivensap"),
            ("2 deciliter room", "2 dl room"),
            ("4 centiliter rum", "4 cl rum"),
            ("1 eetlepel boter", "1 el boter"),
            ("3 eetlepels boter of margarine", "3 el boter of margarine"),
            ("1 theelepel kurkuma", "1 tl kurkuma"),
            ("2 theelepels kaneelpoeder", "2 tl kaneelpoeder"),
            ("½ liter melk", "½ l melk"),
            ("¼ theelepel zout", "¼ tl zout"),
            ("1½ eetlepel olie", "1½ el olie"),
            ("0.5 liter bouillon", "½ l bouillon"),
            ("1-2 eetlepels honing", "1-2 el honing"),
            ("2 teentjes knoflook (10 gram)", "2 teentjes knoflook (10 g)"),
            ("250 gram bloem en 1 theelepel zout", "250 g bloem en 1 tl zout"),
        ],
    )
    def test_abbreviates_a_unit_after_an_amount(self, ingredient: str, written: str):
        parts = _parts(
            ingredients=[ingredient],
            ingredient_groups=[
                IngredientGroup(heading="Voor de saus", ingredients=[ingredient])
            ],
        )

        assert _ingredient_lines(parts) == [f"* {written}.", f"* {written}."]

    @pytest.mark.parametrize(
        "ingredient",
        [
            # No amount before the unit
            "Gram saffraan",
            "Een paar gram saffraan",
            "Zout, een theelepel",
            "Bereidingstijd: 10 minuten",
            # Not the unit's whole word
            "2 literflessen water",
            "1 kilootje aardappels",
            # Already abbreviated
            "500 g bloem",
            "1 kg aardappels",
            "2 tl kaneel",
            "1 el. olie",
            "400 gr gehakt",
            # Not one space after the amount
            "500gram bloem",
        ],
    )
    def test_leaves_a_unit_not_after_an_amount_or_abbreviated(self, ingredient: str):
        assert _ingredient_lines(_parts(ingredients=[ingredient])) == [
            f"* {ingredient}."
        ]

    def test_abbreviates_no_unit_in_the_steps_or_the_tips(self):
        parts = _parts(
            steps=["Kook 1 liter water met 2 eetlepels zout."],
            tips=[Tip(heading="Variatie", paragraphs=["Strooi er 50 gram kaas over."])],
        )

        assert write_description(parts).endswith(
            "# Bereiden\n"
            "\n"
            "Kook 1 liter water met 2 eetlepels zout.\n"
            "\n"
            "# Variatie\n"
            "\n"
            "Strooi er 50 gram kaas over."
        )

    def test_writes_its_own_bullets_again_as_they_are(self):
        ingredients = [
            "1 kilo aardappels (kruimig)",
            "0.5 liter melk",
            "3 eetlepels boter",
            "2 teentjes knoflook (10 gram)",
            "zout",
        ]
        written = _ingredient_lines(_parts(ingredients=ingredients))

        again = _parts(ingredients=[line[2:-1] for line in written])

        assert _ingredient_lines(again) == written

    def test_each_group_has_a_heading_of_its_own(self):
        parts = _parts(
            ingredients=["1 rol deeg"],
            ingredient_groups=[
                IngredientGroup(heading="voor de saus", ingredients=["1 ui"]),
                IngredientGroup(heading="Garnering", ingredients=[]),
                IngredientGroup(heading="Tijden", ingredients=["Oventijd: 20 minuten"]),
            ],
        )

        assert write_description(parts).split("# Bereiden")[0] == (
            "Ontbijt voor 2 personen ca. 10 min.\n"
            "\n"
            "# Ingrediënten\n"
            "\n"
            "* 1 rol deeg.\n"
            "\n"
            "## Voor de saus\n"
            "\n"
            "* 1 ui.\n"
            "\n"
            "## Garnering\n"
            "\n"
            "## Tijden\n"
            "\n"
            "* Oventijd: 20 minuten.\n"
            "\n"
        )

    def test_a_recipe_whose_ingredients_are_all_grouped_opens_on_its_first_group(
        self,
    ):
        parts = _parts(
            ingredients=[],
            ingredient_groups=[
                IngredientGroup(heading="Voor het deeg", ingredients=["200 gram bloem"])
            ],
        )

        assert "# Ingrediënten\n\n## Voor het deeg\n\n* 200 g bloem.\n\n" in (
            write_description(parts)
        )

    def test_steps_are_unnumbered_paragraphs_under_bereiden(self):
        parts = _parts(
            steps=["Kook 0.5 liter water.", "Doe de pasta erin.", "Giet af."]
        )

        assert write_description(parts).endswith(
            "# Bereiden\n\nKook 0.5 liter water.\n\nDoe de pasta erin.\n\nGiet af."
        )

    def test_each_tip_is_a_heading_and_its_paragraphs(self):
        parts = _parts(
            tips=[
                Tip(heading="bereidingstip", paragraphs=["Gebruik roomboter."]),
                Tip(heading="Variatie", paragraphs=["Met kaas.", "Of met ham."]),
            ]
        )

        assert write_description(parts).endswith(
            "Bak de eieren.\n"
            "\n"
            "# Bereidingstip\n"
            "\n"
            "Gebruik roomboter.\n"
            "\n"
            "# Variatie\n"
            "\n"
            "Met kaas.\n"
            "\n"
            "Of met ham."
        )

    def test_every_part_is_one_line_its_whitespace_one_space(self):
        parts = _parts(
            course="  Lunch\n",
            ingredients=["  2 \t eieren\n"],
            ingredient_groups=[
                IngredientGroup(heading="Voor  de\nsaus ", ingredients=["1\nui"])
            ],
            steps=["Bak de\neieren.  ", " Serveer\n\nwarm."],
            tips=[Tip(heading=" Variatie\n", paragraphs=["Met\n kaas."])],
        )

        assert write_description(parts) == (
            "Lunch voor 2 personen ca. 10 min.\n"
            "\n"
            "# Ingrediënten\n"
            "\n"
            "* 2 eieren.\n"
            "\n"
            "## Voor de saus\n"
            "\n"
            "* 1 ui.\n"
            "\n"
            "# Bereiden\n"
            "\n"
            "Bak de eieren.\n"
            "\n"
            "Serveer warm.\n"
            "\n"
            "# Variatie\n"
            "\n"
            "Met kaas."
        )

    def test_writes_no_title(self):
        parts = _parts(title="Een titel die nergens staat")

        assert "Een titel die nergens staat" not in write_description(parts)
