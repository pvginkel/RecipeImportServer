"""Tests of the draft route that need no OpenAI or Trello, on the template's token fixtures.

A draft written, and the task that writes it, are tested in the golden suite,
on the golden pages and the test board.
"""

import gzip
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from app.app_config import AppSettings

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
