"""Tests of the draft routes that need no OpenAI or Trello, on the template's token fixtures.

A draft written, and the task that writes it, are tested in the golden suite,
on the golden pages, the paper recipes and the test board.
"""

import base64
import gzip
import io
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.app_config import AppSettings
from app.config import Settings

_BACKEND_DIR = Path(__file__).resolve().parents[2]

# The most a page's body may hold unzipped, as the route's description states
_CAP_BYTES = 10 * 1024 * 1024

_PAGE = {"link": "https://recepten.example.com/soep", "html": "<h1>Soep</h1>"}

_SETTINGS = {
    "openai_api_key": "OPENAI_API_KEY",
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


def _base64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


_PHOTO = _base64(_picture("JPEG"))
_PHOTOS = {"photos": [_PHOTO, _PHOTO]}


def _headers(token: str | None = None, encoding: str | None = "gzip") -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if encoding is not None:
        headers["Content-Encoding"] = encoding
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _gzipped(page: object) -> bytes:
    return gzip.compress(json.dumps(page).encode("utf-8"))


@pytest.fixture
def user_token(generate_test_jwt) -> str:
    return generate_test_jwt(roles=["user"])


class TestDraftsApi:
    def test_draft_needs_a_token(self, oidc_client):
        response = oidc_client.post(
            "/api/drafts/page", data=_gzipped(_PAGE), headers=_headers()
        )

        assert response.status_code == 401

    def test_draft_refuses_an_invalid_token(self, oidc_client, generate_test_jwt):
        token = generate_test_jwt(roles=["user"], invalid_signature=True)

        response = oidc_client.post(
            "/api/drafts/page", data=_gzipped(_PAGE), headers=_headers(token)
        )

        assert response.status_code == 401

    @pytest.mark.parametrize("roles", [["pipeline"], ["admin"], []])
    def test_draft_refuses_a_token_without_user(
        self, oidc_client, generate_test_jwt, roles: list[str]
    ):
        token = generate_test_jwt(roles=roles)

        response = oidc_client.post(
            "/api/drafts/page", data=_gzipped(_PAGE), headers=_headers(token)
        )

        assert response.status_code == 403

    def test_draft_refuses_a_service_without_openai_or_trello(
        self, oidc_client, user_token: str
    ):
        response = oidc_client.post(
            "/api/drafts/page", data=_gzipped(_PAGE), headers=_headers(user_token)
        )

        assert response.status_code == 503
        assert {k: v for k, v in response.json.items() if k != "correlationId"} == {
            "error": (
                "Cannot write the draft because OPENAI_API_KEY, TRELLO_API_KEY, "
                "TRELLO_TOKEN and TRELLO_BOARD_ID are not set"
            ),
            "details": {"message": "The service is not configured for this operation"},
            "code": "NOT_CONFIGURED",
        }

    def test_draft_takes_a_body_of_the_cap(self, oidc_client, user_token: str):
        page = {"link": _PAGE["link"], "html": ""}
        page["html"] = "x" * (_CAP_BYTES - len(json.dumps(page)))
        body = json.dumps(page).encode("utf-8")
        assert len(body) == _CAP_BYTES

        response = oidc_client.post(
            "/api/drafts/page", data=gzip.compress(body), headers=_headers(user_token)
        )

        # Past the body's checks: the service is not configured
        assert response.status_code == 503

    def test_draft_refuses_a_body_larger_than_the_cap(
        self, oidc_client, user_token: str
    ):
        page = {"link": _PAGE["link"], "html": "x" * _CAP_BYTES}

        response = oidc_client.post(
            "/api/drafts/page", data=_gzipped(page), headers=_headers(user_token)
        )

        assert response.status_code == 413
        assert response.json["code"] == "PAYLOAD_TOO_LARGE"
        assert response.json["error"] == "The body holds more than 10 MiB unzipped"

    @pytest.mark.parametrize(
        ("body", "encoding"),
        [
            pytest.param(json.dumps(_PAGE).encode(), None, id="not gzipped"),
            pytest.param(_gzipped(_PAGE), None, id="gzipped, not said so"),
            pytest.param(_gzipped(_PAGE), "deflate", id="said to be deflate"),
            pytest.param(json.dumps(_PAGE).encode(), "gzip", id="said gzip, not gzip"),
            pytest.param(_gzipped(_PAGE)[:-12], "gzip", id="gzip cut short"),
            pytest.param(_gzipped(_PAGE) * 2, "gzip", id="two gzip streams"),
            pytest.param(b"", "gzip", id="empty"),
        ],
    )
    def test_draft_refuses_a_body_that_is_not_one_gzip_stream(
        self, oidc_client, user_token: str, body: bytes, encoding: str | None
    ):
        response = oidc_client.post(
            "/api/drafts/page", data=body, headers=_headers(user_token, encoding)
        )

        assert response.status_code == 400
        assert response.json["code"] == "VALIDATION_FAILED"
        assert response.json["details"] == {
            "message": "The request contains invalid data"
        }

    @pytest.mark.parametrize(
        ("page", "field"),
        [
            pytest.param({"html": "<h1>Soep</h1>"}, "link", id="no link"),
            pytest.param({"link": _PAGE["link"]}, "html", id="no HTML"),
            pytest.param({**_PAGE, "html": ""}, "html", id="empty HTML"),
            pytest.param({**_PAGE, "link": "/soep"}, "link", id="relative link"),
            pytest.param(
                {**_PAGE, "link": "ftp://example.com/soep"}, "link", id="ftp link"
            ),
            pytest.param({**_PAGE, "html": 12}, "html", id="HTML not text"),
        ],
    )
    def test_draft_refuses_a_page_without_its_link_or_html(
        self, oidc_client, user_token: str, page: dict[str, Any], field: str
    ):
        response = oidc_client.post(
            "/api/drafts/page", data=_gzipped(page), headers=_headers(user_token)
        )

        assert response.status_code == 400
        assert response.json["error"] == "Validation failed"
        assert [error["field"] for error in response.json["details"]["errors"]] == [
            field
        ]

    def test_draft_refuses_a_body_that_is_not_json(self, oidc_client, user_token: str):
        response = oidc_client.post(
            "/api/drafts/page",
            data=gzip.compress(b"<h1>Soep</h1>"),
            headers=_headers(user_token),
        )

        assert response.status_code == 400
        assert response.json["error"] == "Validation failed"

    def test_the_openapi_document_describes_the_draft(self, tmp_path: Path):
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

        operation = document["paths"]["/api/drafts/page"]["post"]

        assert sorted(operation["responses"]) == ["202", "400", "413", "503"]
        body = operation["requestBody"]["content"]["application/json"]["schema"]
        schema = document["components"]["schemas"][body["$ref"].split("/")[-1]]
        assert sorted(schema["required"]) == ["html", "link"]
        description = operation["description"]
        assert "Content-Encoding: gzip" in description
        assert "10 MiB" in description
        assert "GET /api/tasks/{task_id}/status" in description


class TestDraftsFromPhotosApi:
    def test_draft_needs_a_token(self, oidc_client):
        response = oidc_client.post(
            "/api/drafts/photos", json=_PHOTOS, headers=_headers(encoding=None)
        )

        assert response.status_code == 401

    def test_draft_refuses_an_invalid_token(self, oidc_client, generate_test_jwt):
        token = generate_test_jwt(roles=["user"], invalid_signature=True)

        response = oidc_client.post(
            "/api/drafts/photos", json=_PHOTOS, headers=_headers(token, None)
        )

        assert response.status_code == 401

    @pytest.mark.parametrize("roles", [["pipeline"], ["admin"], []])
    def test_draft_refuses_a_token_without_user(
        self, oidc_client, generate_test_jwt, roles: list[str]
    ):
        token = generate_test_jwt(roles=roles)

        response = oidc_client.post(
            "/api/drafts/photos", json=_PHOTOS, headers=_headers(token, None)
        )

        assert response.status_code == 403

    def test_draft_refuses_a_service_without_openai_or_trello(
        self, oidc_client, user_token: str
    ):
        response = oidc_client.post(
            "/api/drafts/photos", json=_PHOTOS, headers=_headers(user_token, None)
        )

        # Past the body's checks: the service is not configured
        assert response.status_code == 503
        assert {k: v for k, v in response.json.items() if k != "correlationId"} == {
            "error": (
                "Cannot write the draft because OPENAI_API_KEY, TRELLO_API_KEY, "
                "TRELLO_TOKEN and TRELLO_BOARD_ID are not set"
            ),
            "details": {"message": "The service is not configured for this operation"},
            "code": "NOT_CONFIGURED",
        }

    @pytest.mark.parametrize(
        ("body", "field"),
        [
            pytest.param({}, "photos", id="no photos"),
            pytest.param({"photos": []}, "photos", id="an empty list"),
            pytest.param({"photos": _PHOTO}, "photos", id="a photo, not a list"),
            pytest.param(
                {"photos": [_PHOTO, "not base64!"]}, "photos.1", id="not base64"
            ),
            pytest.param({"photos": [_PHOTO, 12]}, "photos.1", id="a number"),
        ],
    )
    def test_draft_refuses_a_body_without_its_photos(
        self, oidc_client, user_token: str, body: dict[str, Any], field: str
    ):
        response = oidc_client.post(
            "/api/drafts/photos", json=body, headers=_headers(user_token, None)
        )

        assert response.status_code == 400
        assert response.json["error"] == "Validation failed"
        assert [error["field"] for error in response.json["details"]["errors"]] == [
            field
        ]

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(b"<h1>Soep</h1>", id="not JSON"),
            pytest.param(b"", id="empty"),
            pytest.param(b'["photo"]', id="not an object"),
            pytest.param(gzip.compress(json.dumps(_PHOTOS).encode()), id="gzipped"),
        ],
    )
    def test_draft_refuses_a_body_that_is_not_json(
        self, oidc_client, user_token: str, body: bytes
    ):
        response = oidc_client.post(
            "/api/drafts/photos", data=body, headers=_headers(user_token, None)
        )

        assert response.status_code == 400
        assert response.json["error"] == "Validation failed"

    @pytest.mark.parametrize(
        ("photo", "reason"),
        [
            pytest.param(_picture("PNG"), "it is a PNG file", id="a PNG"),
            pytest.param(b"<h1>Soep</h1>", "cannot identify image file", id="text"),
            pytest.param(
                _picture("JPEG")[:-200], "Truncated File Read", id="cut short"
            ),
        ],
    )
    def test_draft_refuses_a_photo_that_is_not_a_jpeg_naming_it(
        self, oidc_client, user_token: str, photo: bytes, reason: str
    ):
        body = {"photos": [_PHOTO, _base64(photo)]}

        response = oidc_client.post(
            "/api/drafts/photos", json=body, headers=_headers(user_token, None)
        )

        # Before the service's settings are looked at
        assert response.status_code == 400
        assert response.json["code"] == "VALIDATION_FAILED"
        assert response.json["error"].startswith("Photo 1 is not a JPEG: ")
        assert reason in response.json["error"]

    @pytest.mark.parametrize(
        "photo",
        [
            pytest.param(_PHOTO[:-1], id="base64 cut short"),
            pytest.param(_base64(_picture("PNG")), id="a PNG"),
        ],
    )
    def test_no_refusal_holds_the_photo_sent(
        self,
        oidc_client,
        user_token: str,
        caplog: pytest.LogCaptureFixture,
        photo: str,
    ):
        caplog.set_level(logging.DEBUG)

        response = oidc_client.post(
            "/api/drafts/photos",
            json={"photos": [photo]},
            headers=_headers(user_token, None),
        )

        assert response.status_code == 400
        # No run of the photo's base64 as long as a short word
        for start in range(0, len(photo) - 8):
            assert photo[start : start + 8] not in response.get_data(as_text=True)
            assert photo[start : start + 8] not in caplog.text

    def test_the_openapi_document_describes_the_draft_from_photos(self, tmp_path: Path):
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

        operation = document["paths"]["/api/drafts/photos"]["post"]

        assert sorted(operation["responses"]) == ["202", "400", "413", "503"]
        body = operation["requestBody"]["content"]["application/json"]["schema"]
        schema = document["components"]["schemas"][body["$ref"].split("/")[-1]]
        assert schema["required"] == ["photos"]
        assert schema["properties"]["photos"]["minItems"] == 1
        assert schema["properties"]["photos"]["items"] == {
            "format": "base64",
            "type": "string",
        }
        description = operation["description"]
        assert "GET /api/tasks/{task_id}/status" in description
        for part in [
            "``photo``",
            "``box``",
            "``left``",
            "``bottom``",
            "counting from 0",
        ]:
            assert part in description


class TestDraftsFromPhotosApiWithASmallUploadCap:
    @pytest.fixture
    def test_settings(self, test_settings: Settings) -> Settings:
        return test_settings.model_copy(update={"max_upload_size_mb": 1})

    def test_draft_refuses_a_body_larger_than_the_cap(
        self, oidc_client, user_token: str
    ):
        body = {"photos": [_base64(b"\xff" * 1024 * 1024)]}

        response = oidc_client.post(
            "/api/drafts/photos", json=body, headers=_headers(user_token, None)
        )

        assert response.status_code == 413
        assert _base64(b"\xff" * 6) not in response.get_data(as_text=True)


@pytest.mark.parametrize("unset", list(_SETTINGS))
class TestDraftsApiPartlyConfigured:
    @pytest.fixture
    def test_app_settings(
        self, test_app_settings: AppSettings, unset: str
    ) -> AppSettings:
        given = {name: f"a {name}" for name in _SETTINGS if name != unset}
        return test_app_settings.model_copy(update=given)

    def test_draft_names_only_what_is_missing(
        self, oidc_client, user_token: str, unset: str
    ):
        response = oidc_client.post(
            "/api/drafts/page", data=_gzipped(_PAGE), headers=_headers(user_token)
        )

        assert response.status_code == 503
        assert response.json["error"] == (
            f"Cannot write the draft because {_SETTINGS[unset]} is not set"
        )

    def test_draft_from_photos_names_only_what_is_missing(
        self, oidc_client, user_token: str, unset: str
    ):
        response = oidc_client.post(
            "/api/drafts/photos", json=_PHOTOS, headers=_headers(user_token, None)
        )

        assert response.status_code == 503
        assert response.json["error"] == (
            f"Cannot write the draft because {_SETTINGS[unset]} is not set"
        )
