"""The template writes today's kept cards again, byte for byte, from their parts; a paper card's picture reads."""

from pathlib import Path

import pytest

from app.services.recipe_card import (
    IngredientGroup,
    RecipeParts,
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

    def test_its_line_reads_back_as_the_picture(self) -> None:
        picture = PhotoPicture(photo=1, left=120, top=80, right=940, bottom=610)

        assert picture.line() == "1 120 80 940 610"
        assert PhotoPicture.read(picture.line()) == picture

    @pytest.mark.parametrize(
        "line",
        ["0 120 80 940", "0 120 80 940 610 1", "0 -1 80 940 610", "a b c d e"],
    )
    def test_refuses_a_line_that_is_not_a_photo_and_a_box(self, line: str) -> None:
        with pytest.raises(ValueError, match="Not a photo and a box"):
            PhotoPicture.read(line)


_PARTS = RecipeParts(
    title="Soep van de dag",
    course="Voorgerecht",
    servings=1,
    time_minutes=None,
    preparation_minutes=None,
    inactive_minutes=None,
    cooking_minutes=None,
    ingredients=["1 ui", "½ l bouillon"],
    ingredient_groups=[
        IngredientGroup(heading="Voor de croutons", ingredients=["1 snee brood"]),
        IngredientGroup(heading="Benodigdheden", ingredients=[]),
    ],
    steps=["Snipper de ui.", "Kook de soep."],
    notes=["met room", "1 ui: of 2 sjalotjes."],
)


class TestReadDescription:
    @pytest.mark.parametrize(
        "update",
        [
            pytest.param({}, id="no time, notes"),
            pytest.param({"notes": []}, id="no notes"),
            pytest.param({"time_minutes": 45}, id="minutes"),
            pytest.param({"time_minutes": 60}, id="an hour"),
            pytest.param({"time_minutes": 1535}, id="hours and minutes"),
            pytest.param(
                {
                    "time_minutes": 1535,
                    "preparation_minutes": 35,
                    "inactive_minutes": 1440,
                    "cooking_minutes": 60,
                },
                id="three times named apart",
            ),
            pytest.param(
                {"time_minutes": 90, "preparation_minutes": 30, "cooking_minutes": 60},
                id="two times named apart",
            ),
        ],
    )
    def test_reads_back_the_parts_the_template_wrote(
        self, update: dict[str, object]
    ) -> None:
        parts = _PARTS.model_copy(update=update)

        read = read_description(parts.title, write_description(parts))

        assert read == parts

    def test_reads_the_sum_of_the_times_named_apart_as_the_time(self) -> None:
        parts = _PARTS.model_copy(
            update={"preparation_minutes": 10, "cooking_minutes": 30}
        )

        read = read_description(parts.title, write_description(parts))

        assert read == parts.model_copy(update={"time_minutes": 40})

    @pytest.mark.parametrize(
        ("description", "error"),
        [
            pytest.param(
                "Voorgerecht voor 2 personen.\n\n# Ingrediënten\n\n- 1 ui\n\n# Bereiden",
                "Not an ingredient's bullet",
                id="an ingredient not a bullet",
            ),
            pytest.param(
                "Voorgerecht voor 2 personen ca. 90 minuten.\n\n# Ingrediënten\n\n"
                "# Bereiden",
                "The first line is not today's",
                id="a time not written as the card writes it",
            ),
            pytest.param(
                "Voorgerecht voor 2 personen ca. 40 min (koken 30 min, wachten 10 min)."
                "\n\n# Ingrediënten\n\n# Bereiden",
                "Not a time named apart",
                id="a time named apart by another name",
            ),
            pytest.param(
                "Voorgerecht voor 2 personen.\n\n# Ingrediënten\n\n# Bereiden\n\n"
                "Kook de soep.\n\n# Aantekeningen\n\n* met room",
                "The alert",
                id="notes without the alert",
            ),
            pytest.param(
                "Voorgerecht voor 2 personen.\n\n"
                "Let op: lees de aantekeningen onderaan voordat je begint.\n\n"
                "# Ingrediënten\n\n# Bereiden\n\nKook de soep.",
                "The alert",
                id="the alert without notes",
            ),
            pytest.param(
                "Voorgerecht voor 2 personen.\n\n# Ingrediënten\n\n# Bereiden\n\n"
                "Kook de soep.\n\n# Variatie\n\nMet room.",
                "A heading among the steps",
                id="a tip",
            ),
            pytest.param(
                "Voorgerecht voor 2 personen.\n\n"
                "Let op: lees de aantekeningen onderaan voordat je begint.\n\n"
                "# Ingrediënten\n\n# Bereiden\n\nKook de soep.\n\n"
                "# Aantekeningen\n\nmet room",
                "Not a note's bullet",
                id="a note not a bullet",
            ),
        ],
    )
    def test_refuses_a_description_not_in_todays_format(
        self, description: str, error: str
    ) -> None:
        with pytest.raises(ValueError, match=error):
            read_description("Soep", description)
