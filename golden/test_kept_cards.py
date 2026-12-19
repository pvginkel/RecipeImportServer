"""The template writes today's kept cards again, byte for byte, from their parts; a paper card's picture reads."""

from pathlib import Path

import pytest

from app.services.recipe_card import (
    IngredientGroup,
    RecipeParts,
    Tip,
    write_description,
)
from kept_cards import KeptCard, PhotoPicture, kept_card_paths, read_description
from paper import paper_card_paths


class TestKeptCards:
    @pytest.mark.parametrize(
        "path", kept_card_paths() + paper_card_paths(), ids=lambda path: path.stem
    )
    def test_the_template_writes_the_kept_card_again(self, path: Path) -> None:
        card = KeptCard.read(path)

        assert card.text() == path.read_bytes().decode("utf-8")

    @pytest.mark.parametrize("path", paper_card_paths(), ids=lambda path: path.stem)
    def test_a_paper_cards_picture_is_a_photo_and_a_box_or_none(
        self, path: Path
    ) -> None:
        picture = PhotoPicture.read(KeptCard.read(path).picture)

        assert picture is None or (
            picture.left < picture.right and picture.top < picture.bottom
        )


class TestPhotoPicture:
    def test_reads_the_photo_and_the_box(self) -> None:
        assert PhotoPicture.read("1 120 80 940 610") == PhotoPicture(
            photo=1, left=120, top=80, right=940, bottom=610
        )

    def test_an_empty_line_is_none(self) -> None:
        assert PhotoPicture.read(None) is None

    @pytest.mark.parametrize(
        "line",
        ["0 120 80 940", "0 120 80 940 610 1", "0 -1 80 940 610", "a b c d e"],
    )
    def test_refuses_a_line_that_is_not_a_photo_and_a_box(self, line: str) -> None:
        with pytest.raises(ValueError, match="Not a photo and a box"):
            PhotoPicture.read(line)


class TestReadDescription:
    def test_reads_back_the_parts_the_template_wrote(self) -> None:
        parts = RecipeParts(
            title="Soep van de dag",
            course="Voorgerecht",
            servings=1,
            time_minutes=None,
            ingredients=["1 ui", "½ l bouillon"],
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
