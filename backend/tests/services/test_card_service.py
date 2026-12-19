"""Tests of the card service that need no Trello: its refusals and the cover.

A card made, from each kind of picture, is tested in the golden suite, on the
test board.
"""

import io

import pytest
from PIL import Image

from app.core_exceptions import ExternalServiceException
from app.exceptions import NotConfiguredException, ValidationException
from app.services.card_service import (
    MAX_PICTURE_BYTES,
    CardService,
    cover_of,
    download_picture,
    read_capped,
)

# A link no host answers: .invalid never resolves
_UNREACHABLE_LINK = "https://pictures.invalid/soep.jpg"

_NOT_CONFIGURED = (
    "Cannot make the card because TRELLO_API_KEY, TRELLO_TOKEN and "
    "TRELLO_BOARD_ID are not set"
)


def _picture(fmt: str, mode: str = "RGB", size: tuple[int, int] = (40, 30)) -> bytes:
    data = io.BytesIO()
    Image.new(mode, size, "red").save(data, fmt)
    return data.getvalue()


def _opened(data: bytes) -> Image.Image:
    picture = Image.open(io.BytesIO(data))
    picture.load()
    return picture


# A PNG whose header chunk holds 4 bytes, not 13: Pillow raises ValueError on it
_BROKEN_PNG = b"\x89PNG\r\n\x1a\n" + (4).to_bytes(4, "big") + b"IHDR" + bytes(8)

_NOT_JPEGS = [
    pytest.param(_picture("PNG"), "it is a PNG file", id="a PNG"),
    pytest.param(_picture("WEBP"), "it is a WEBP file", id="a WebP"),
    pytest.param(b"<h1>Soep</h1>", "cannot identify image file", id="no picture"),
    pytest.param(_picture("JPEG")[:-200], "Truncated File Read", id="cut short"),
    pytest.param(_BROKEN_PNG, "Truncated IHDR chunk", id="a broken PNG"),
]


class TestCardService:
    @pytest.mark.parametrize(("jpeg", "reason"), _NOT_JPEGS)
    def test_start_make_card_refuses_a_jpeg_that_is_not_one(
        self, container, jpeg: bytes, reason: str
    ):
        with pytest.raises(ValidationException) as raised:
            container.card_service().start_make_card(
                "Soep", "Soep.", "Soep", None, jpeg, None
            )

        assert raised.value.message.startswith("The picture sent is not a JPEG: ")
        assert reason in raised.value.message
        assert raised.value.error_code == "VALIDATION_FAILED"

    @pytest.mark.parametrize(
        ("picture_link", "picture_jpeg"),
        [
            pytest.param(None, None, id="no picture"),
            pytest.param(_UNREACHABLE_LINK, None, id="a link"),
            pytest.param(None, _picture("JPEG"), id="a JPEG"),
        ],
    )
    def test_start_make_card_refuses_a_service_without_trello(
        self, container, picture_link: str | None, picture_jpeg: bytes | None
    ):
        card_service: CardService = container.card_service()

        with pytest.raises(NotConfiguredException) as raised:
            card_service.start_make_card(
                "Soep", "Soep.", "Soep", picture_link, picture_jpeg, None
            )

        assert raised.value.message == _NOT_CONFIGURED

    def test_make_card_makes_none_where_the_picture_does_not_download(self, container):
        # Trello is not configured: a card being made would refuse so instead
        with pytest.raises(ExternalServiceException) as raised:
            container.card_service().make_card(
                "a list", "Soep", "Soep.", _UNREACHABLE_LINK, None
            )

        assert raised.value.message.startswith(
            "Cannot make the card because external service failed: the picture "
            f"at {_UNREACHABLE_LINK} could not be downloaded"
        )

    @pytest.mark.parametrize(
        "picture_jpeg",
        [
            pytest.param(None, id="no picture"),
            pytest.param(_picture("JPEG"), id="a JPEG"),
        ],
    )
    def test_make_card_refuses_a_service_without_trello(
        self, container, picture_jpeg: bytes | None
    ):
        with pytest.raises(NotConfiguredException) as raised:
            container.card_service().make_card(
                "a list", "Soep", "Soep.", None, picture_jpeg
            )

        assert raised.value.message == _NOT_CONFIGURED


class TestDownloadPicture:
    def test_refuses_a_link_that_cannot_be_reached(self):
        with pytest.raises(ExternalServiceException) as raised:
            download_picture(_UNREACHABLE_LINK)

        assert raised.value.message.startswith(
            "Cannot make the card because external service failed: the picture "
            f"at {_UNREACHABLE_LINK} could not be downloaded: "
        )


class TestReadCapped:
    def test_joins_the_chunks(self):
        assert read_capped([b"ab", b"", b"cd"], _UNREACHABLE_LINK) == b"abcd"

    def test_takes_a_picture_of_the_cap(self):
        chunks = [b"x" * (MAX_PICTURE_BYTES - 1), b"x"]

        assert len(read_capped(chunks, _UNREACHABLE_LINK)) == MAX_PICTURE_BYTES

    def test_refuses_a_picture_larger_than_the_cap(self):
        chunks = [b"x" * MAX_PICTURE_BYTES, b"x", b"never read"]

        with pytest.raises(ExternalServiceException) as raised:
            read_capped(iter(chunks), _UNREACHABLE_LINK)

        assert raised.value.message == (
            "Cannot make the card because external service failed: the picture "
            f"at {_UNREACHABLE_LINK} holds more than 20 MiB"
        )


class TestCoverOf:
    def test_a_jpeg_is_uploaded_as_it_came(self):
        jpeg = _picture("JPEG")

        cover = cover_of(jpeg, "https://example.com/recepten/soep.jpg?w=640")

        assert cover.name == "soep.jpg"
        assert cover.data == jpeg
        assert cover.mime_type == "image/jpeg"

    @pytest.mark.parametrize(
        ("link", "name"),
        [
            pytest.param("https://example.com/soep.webp", "soep.jpg", id=".webp"),
            pytest.param("https://example.com/w_640/soep.jpg", "soep.jpg", id=".jpg"),
            pytest.param("https://example.com/soep", "soep.jpg", id="no suffix"),
        ],
    )
    def test_a_webp_is_re_encoded_to_jpeg_whatever_its_link(self, link: str, name: str):
        cover = cover_of(_picture("WEBP"), link)

        assert cover.name == name
        assert cover.mime_type == "image/jpeg"
        picture = _opened(cover.data)
        assert picture.format == "JPEG"
        assert picture.size == (40, 30)

    def test_a_webp_with_transparency_is_re_encoded_to_jpeg(self):
        cover = cover_of(_picture("WEBP", "RGBA"), "https://example.com/soep.webp")

        picture = _opened(cover.data)
        assert picture.format == "JPEG"
        assert picture.mode == "RGB"

    def test_a_jpeg_behind_a_webp_link_stays_as_it_came(self):
        jpeg = _picture("JPEG")

        cover = cover_of(jpeg, "https://example.com/soep.webp")

        assert cover.name == "soep.webp"
        assert cover.data == jpeg
        assert cover.mime_type == "image/jpeg"

    def test_a_png_is_uploaded_as_it_came(self):
        png = _picture("PNG")

        cover = cover_of(png, "https://example.com/soep.png")

        assert cover.data == png
        assert cover.mime_type == "image/png"

    def test_a_link_without_a_name_names_the_cover_picture(self):
        assert cover_of(_picture("JPEG"), "https://example.com/").name == "picture"

    @pytest.mark.parametrize(
        ("data", "reason"),
        [
            pytest.param(b"<h1>Soep</h1>", "cannot identify image file", id="a page"),
            pytest.param(
                _picture("JPEG")[:-200], "Truncated File Read", id="cut short"
            ),
            pytest.param(_BROKEN_PNG, "Truncated IHDR chunk", id="a broken PNG"),
        ],
    )
    def test_refuses_what_is_no_picture(self, data: bytes, reason: str):
        with pytest.raises(ExternalServiceException) as raised:
            cover_of(data, "https://example.com/soep.jpg")

        assert raised.value.message.startswith(
            "Cannot make the card because external service failed: the picture "
            "at https://example.com/soep.jpg is no picture: "
        )
        assert reason in raised.value.message

    def test_refuses_a_picture_without_a_mime_type(self):
        with pytest.raises(ExternalServiceException) as raised:
            cover_of(_picture("QOI"), "https://example.com/soep.qoi")

        assert raised.value.message.endswith(
            "the picture at https://example.com/soep.qoi is a QOI file, which "
            "has no MIME type"
        )
