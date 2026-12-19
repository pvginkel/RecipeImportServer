"""The template writes today's kept cards again, byte for byte, from their parts."""

from pathlib import Path

import pytest

from app.services.recipe_card import (
    IngredientGroup,
    RecipeParts,
    Tip,
    write_description,
)
from kept_cards import KeptCard, kept_card_paths, read_description


class TestKeptCards:
    @pytest.mark.parametrize("path", kept_card_paths(), ids=lambda path: path.stem)
    def test_the_template_writes_the_kept_card_again(self, path: Path) -> None:
        card = KeptCard.read(path)

        assert card.text() == path.read_bytes().decode("utf-8")


class TestReadDescription:
    def test_reads_back_the_parts_the_template_wrote(self) -> None:
        parts = RecipeParts(
            title="Soep van de dag",
            course="Voorgerecht",
            servings=1,
            time_minutes=None,
            ingredients=["1 ui", "½ liter bouillon"],
            ingredient_groups=[
                IngredientGroup(
                    heading="Voor de croutons", ingredients=["1 snee brood"]
                ),
                IngredientGroup(heading="Benodigdheden", ingredients=[]),
            ],
            steps=["Snipper de ui.", "Kook de soep."],
            tips=[Tip(heading="Variatie", paragraphs=["Met room.", "Of met kaas."])],
        )

        read = read_description(parts.title, write_description(parts))

        assert read == parts

    def test_refuses_a_description_not_in_todays_format(self) -> None:
        with pytest.raises(ValueError, match="Not an ingredient's bullet"):
            read_description(
                "Soep",
                "Voorgerecht voor 2 personen.\n\n# Ingrediënten\n\n- 1 ui\n\n# Bereiden",
            )
