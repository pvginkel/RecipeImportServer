"""Tests of the card route that need no Trello, on the template's token fixtures.

A card made, and the task that makes it, are tested in the golden suite, on
the test board.
"""

import base64
import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.app_config import AppSettings
from app.config import Settings

_BACKEND_DIR = Path(__file__).resolve().parents[2]

_LINK = "https://recepten.example.com/soep.jpg"

_SETTINGS = {
    "trello_api_key": "TRELLO_API_KEY",
    "trello_token": "TRELLO_TOKEN",
    "trello_board_id": "TRELLO_BOARD_ID",
}

# Spectree documents only the first app a process creates, and the suite
# creates many, so the document comes from an app built in a fresh process
_DUMP_DOCUMENT = """
import json
import sys

from app import create_app

app = create_app(skip_background_services=True)
response = app.test_client().get("/api/docs/openapi.json")
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(response.get_json(), f)
"""


def _picture(fmt: str) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(data, fmt)
    return data.getvalue()


# A PNG whose header chunk holds 4 bytes, not 13: Pillow raises ValueError on it
_BROKEN_PNG = b"\x89PNG\r\n\x1a\n" + (4).to_bytes(4, "big") + b"IHDR" + bytes(8)


def _base64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


_CARD: dict[str, Any] = {
    "title": "Soep",
    "description": "Hoofdgerecht voor 4 personen.\n\n# Ingrediënten\n\n* 1 ui.",
    "list": "Soep",
}
_JPEG = _base64(_picture("JPEG"))


def _headers(token: str | None = None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return headers


@pytest.fixture
def user_token(generate_test_jwt) -> str:
    return generate_test_jwt(roles=["user"])


class TestCardsApi:
    def test_card_needs_a_token(self, oidc_client):
        response = oidc_client.post("/api/cards", json=_CARD, headers=_headers())

        assert response.status_code == 401

    def test_card_refuses_an_invalid_token(self, oidc_client, generate_test_jwt):
        token = generate_test_jwt(roles=["user"], invalid_signature=True)

        response = oidc_client.post("/api/cards", json=_CARD, headers=_headers(token))

        assert response.status_code == 401

    @pytest.mark.parametrize("roles", [["pipeline"], ["admin"], []])
    def test_card_refuses_a_token_without_user(
        self, oidc_client, generate_test_jwt, roles: list[str]
    ):
        token = generate_test_jwt(roles=roles)

        response = oidc_client.post("/api/cards", json=_CARD, headers=_headers(token))

        assert response.status_code == 403

    def test_card_refuses_a_service_without_trello(self, oidc_client, user_token: str):
        response = oidc_client.post(
            "/api/cards", json=_CARD, headers=_headers(user_token)
        )

        assert response.status_code == 503
        assert {k: v for k, v in response.json.items() if k != "correlationId"} == {
            "error": (
                "Cannot make the card because TRELLO_API_KEY, TRELLO_TOKEN and "
                "TRELLO_BOARD_ID are not set"
            ),
            "details": {"message": "The service is not configured for this operation"},
            "code": "NOT_CONFIGURED",
        }

    @pytest.mark.parametrize(
        "card",
        [
            pytest.param(_CARD, id="no picture"),
            pytest.param({**_CARD, "picture_link": None}, id="no picture, said so"),
            pytest.param({**_CARD, "picture_link": _LINK}, id="a link"),
            pytest.param({**_CARD, "picture_jpeg": _JPEG}, id="a JPEG"),
            pytest.param({**_CARD, "description": ""}, id="no description"),
        ],
    )
    def test_card_takes_a_card_as_reviewed(
        self, oidc_client, user_token: str, card: dict[str, Any]
    ):
        response = oidc_client.post(
            "/api/cards", json=card, headers=_headers(user_token)
        )

        # Past the body's checks: the service is not configured
        assert response.status_code == 503

    @pytest.mark.parametrize(
        ("card", "field"),
        [
            pytest.param(
                {k: v for k, v in _CARD.items() if k != "title"}, "title", id="no title"
            ),
            pytest.param({**_CARD, "title": ""}, "title", id="empty title"),
            pytest.param(
                {k: v for k, v in _CARD.items() if k != "description"},
                "description",
                id="no description",
            ),
            pytest.param(
                {k: v for k, v in _CARD.items() if k != "list"}, "list", id="no list"
            ),
            pytest.param({**_CARD, "list": ""}, "list", id="empty list"),
            pytest.param({**_CARD, "title": 12}, "title", id="title not text"),
            pytest.param(
                {**_CARD, "picture_link": "/soep.jpg"},
                "picture_link",
                id="relative link",
            ),
            pytest.param(
                {**_CARD, "picture_link": "ftp://example.com/soep.jpg"},
                "picture_link",
                id="ftp link",
            ),
            pytest.param(
                {**_CARD, "picture_jpeg": "not base64!"},
                "picture_jpeg",
                id="JPEG not base64",
            ),
            pytest.param(
                {**_CARD, "picture_link": _LINK, "picture_jpeg": _JPEG},
                "picture_jpeg",
                id="a link and a JPEG",
            ),
        ],
    )
    def test_card_refuses_a_card_that_is_not_one(
        self, oidc_client, user_token: str, card: dict[str, Any], field: str
    ):
        response = oidc_client.post(
            "/api/cards", json=card, headers=_headers(user_token)
        )

        assert response.status_code == 400
        assert response.json["error"] == "Validation failed"
        assert [error["field"] for error in response.json["details"]["errors"]] == [
            field
        ]

    def test_card_refuses_a_link_and_a_jpeg_saying_so(
        self, oidc_client, user_token: str
    ):
        card = {**_CARD, "picture_link": _LINK, "picture_jpeg": _JPEG}

        response = oidc_client.post(
            "/api/cards", json=card, headers=_headers(user_token)
        )

        assert response.json["details"]["errors"][0]["message"] == (
            "Value error, A card's picture is a link or a JPEG, not both"
        )

    @pytest.mark.parametrize(
        ("picture", "reason"),
        [
            pytest.param(_picture("PNG"), "it is a PNG file", id="a PNG"),
            pytest.param(b"<h1>Soep</h1>", "cannot identify image file", id="text"),
            pytest.param(
                _picture("JPEG")[:-200], "Truncated File Read", id="cut short"
            ),
            pytest.param(_BROKEN_PNG, "Truncated IHDR chunk", id="a broken PNG"),
        ],
    )
    def test_card_refuses_a_jpeg_that_is_not_one(
        self, oidc_client, user_token: str, picture: bytes, reason: str
    ):
        card = {**_CARD, "picture_jpeg": _base64(picture)}

        response = oidc_client.post(
            "/api/cards", json=card, headers=_headers(user_token)
        )

        # Before the service's settings are looked at
        assert response.status_code == 400
        assert response.json["code"] == "VALIDATION_FAILED"
        assert response.json["error"].startswith("The picture sent is not a JPEG: ")
        assert reason in response.json["error"]

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(b"<h1>Soep</h1>", id="not JSON"),
            pytest.param(b"", id="empty"),
            pytest.param(b'["Soep"]', id="not an object"),
        ],
    )
    def test_card_refuses_a_body_that_is_not_a_card(
        self, oidc_client, user_token: str, body: bytes
    ):
        response = oidc_client.post(
            "/api/cards", data=body, headers=_headers(user_token)
        )

        assert response.status_code == 400
        assert response.json["error"] == "Validation failed"

    def test_the_openapi_document_describes_making_a_card(self, tmp_path: Path):
        document_file = tmp_path / "openapi.json"
        result = subprocess.run(
            [sys.executable, "-c", _DUMP_DOCUMENT, str(document_file)],
            cwd=_BACKEND_DIR,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stderr
        document = json.loads(document_file.read_text(encoding="utf-8"))

        operation = document["paths"]["/api/cards"]["post"]

        assert sorted(operation["responses"]) == [
            "202",
            "400",
            "409",
            "413",
            "502",
            "503",
        ]
        body = operation["requestBody"]["content"]["application/json"]["schema"]
        schema = document["components"]["schemas"][body["$ref"].split("/")[-1]]
        assert sorted(schema["required"]) == ["description", "list", "title"]
        assert sorted(schema["properties"]) == [
            "description",
            "list",
            "picture_jpeg",
            "picture_link",
            "title",
        ]
        description = operation["description"]
        assert "GET /api/tasks/{task_id}/status" in description
        assert "``link``" in description


class TestCardsApiWithASmallUploadCap:
    @pytest.fixture
    def test_settings(self, test_settings: Settings) -> Settings:
        return test_settings.model_copy(update={"max_upload_size_mb": 1})

    def test_card_refuses_a_body_larger_than_the_cap(
        self, oidc_client, user_token: str
    ):
        card = {**_CARD, "picture_jpeg": _base64(b"\xff" * 1024 * 1024)}

        response = oidc_client.post(
            "/api/cards", json=card, headers=_headers(user_token)
        )

        assert response.status_code == 413


@pytest.mark.parametrize("unset", list(_SETTINGS))
class TestCardsApiPartlyConfigured:
    @pytest.fixture
    def test_app_settings(
        self, test_app_settings: AppSettings, unset: str
    ) -> AppSettings:
        given = {name: f"a {name}" for name in _SETTINGS if name != unset}
        return test_app_settings.model_copy(update=given)

    def test_card_names_only_what_is_missing(
        self, oidc_client, user_token: str, unset: str
    ):
        response = oidc_client.post(
            "/api/cards", json=_CARD, headers=_headers(user_token)
        )

        assert response.status_code == 503
        assert response.json["error"] == (
            f"Cannot make the card because {_SETTINGS[unset]} is not set"
        )
