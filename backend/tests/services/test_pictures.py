"""Tests of reading pictures whole, on pictures made for the tests."""

import io

import pytest
from PIL import Image

from app.exceptions import ValidationException
from app.services.pictures import UNREADABLE, read_whole, require_jpeg


def _picture(fmt: str, size: tuple[int, int] = (40, 30)) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", size, "red").save(data, fmt)
    return data.getvalue()


class TestReadWhole:
    def test_reads_a_picture_of_any_format(self):
        picture = read_whole(_picture("PNG"))

        assert (picture.format, picture.size) == ("PNG", (40, 30))

    def test_refuses_a_picture_cut_short(self):
        with pytest.raises(UNREADABLE):
            read_whole(_picture("JPEG")[:-200])


class TestRequireJpeg:
    def test_is_the_jpeg_decoded(self):
        assert require_jpeg(_picture("JPEG", (30, 40)), "The photo").size == (30, 40)

    @pytest.mark.parametrize(
        ("data", "reason"),
        [
            pytest.param(_picture("PNG"), "it is a PNG file", id="a PNG"),
            pytest.param(b"<h1>Taart</h1>", "cannot identify image file", id="text"),
            pytest.param(
                _picture("JPEG")[:-200], "Truncated File Read", id="cut short"
            ),
        ],
    )
    def test_refuses_what_is_not_a_whole_jpeg_naming_it(self, data: bytes, reason: str):
        with pytest.raises(ValidationException) as raised:
            require_jpeg(data, "The photo")

        assert raised.value.message.startswith("The photo is not a JPEG: ")
        assert reason in raised.value.message
