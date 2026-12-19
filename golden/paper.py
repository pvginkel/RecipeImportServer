"""The paper recipes: each one's photos, sent as the app sends a page, and its kept card.

The golden folder's ``paper/`` holds each paper recipe's photos,
``NAME-1.jpg``, ``NAME-2.jpg`` and on, in the order of that number, beside its
kept card ``NAME.LANG.txt``, LANG the paper's language: ``nl`` is compared as
a Dutch page, any other as a translated page. A card's ``Image:`` line is the
dish's picture, a ``PhotoPicture``, or empty for none. The photos are kept as
Mariska took them; the app sends each page scaled to 2,000 px on its long side
and turned upright by its orientation tag, a JPEG
(RecipeImportClient's ``photos/Photo.kt``), and so does the check.
"""

import io
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from kept_cards import GOLDEN_FOLDER

PAPER_FOLDER = GOLDEN_FOLDER / "paper"

# The long side the app sends a larger page at, and the quality of its JPEG
LONG_SIDE = 2000
JPEG_QUALITY = 90

_PHOTO = re.compile(r"(?P<name>[^.]+)-(?P<number>[0-9]+)\.jpg")
_CARD = re.compile(r"(?P<name>[^.]+)\.(?P<language>[a-z]+)\.txt")


@dataclass(frozen=True)
class PaperRecipe:
    """A paper recipe's photos, in their order, and its kept cards; it has one."""

    name: str
    photos: list[Path]
    cards: list[Path]

    def language(self, card: Path) -> str:
        """The language of the paper, as the card's name gives it."""
        named = _CARD.fullmatch(card.name)
        assert named, f"{card.name} is not NAME.LANG.txt"
        return named["language"]


def paper_recipes() -> list[PaperRecipe]:
    """The paper recipes, by name: each one that has photos or a kept card."""
    photos: dict[str, list[tuple[int, Path]]] = {}
    for path in PAPER_FOLDER.glob("*.jpg"):
        photo = _PHOTO.fullmatch(path.name)
        assert photo, f"{path} is not NAME-N.jpg, a paper recipe's photo"
        photos.setdefault(photo["name"], []).append((int(photo["number"]), path))
    cards: dict[str, list[Path]] = {}
    for path in PAPER_FOLDER.glob("*.txt"):
        card = _CARD.fullmatch(path.name)
        assert card, f"{path} is not NAME.LANG.txt, a paper recipe's kept card"
        cards.setdefault(card["name"], []).append(path)
    return [
        PaperRecipe(
            name=name,
            photos=[path for _, path in sorted(photos.get(name, []))],
            cards=sorted(cards.get(name, [])),
        )
        for name in sorted(photos.keys() | cards.keys())
    ]


def paper_card_paths() -> list[Path]:
    """The paper recipes' kept cards, by name."""
    return sorted(PAPER_FOLDER.glob("*.txt"))


def as_sent(photo: Path) -> bytes:
    """The photo as the app sends a page: upright, at most LONG_SIDE on its long side, a JPEG."""
    with Image.open(photo) as taken:
        upright = ImageOps.exif_transpose(taken)
    long_side = max(upright.size)
    if long_side > LONG_SIDE:
        scale = LONG_SIDE / long_side
        upright = upright.resize(
            (round(upright.width * scale), round(upright.height * scale)),
            Image.Resampling.LANCZOS,
        )
    sent = io.BytesIO()
    upright.convert("RGB").save(sent, "JPEG", quality=JPEG_QUALITY)
    return sent.getvalue()
