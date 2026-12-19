"""Tests of the app's release upload, on the template's token fixtures."""

import io
from pathlib import Path
from typing import Any

import pytest

from app.app_config import AppSettings
from app.config import Settings

_APK = b"PK\x03\x04 a release"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _form(version_code: str = "7", apk: bytes = _APK) -> dict[str, Any]:
    return {"version_code": version_code, "apk": (io.BytesIO(apk), "app-release.apk")}


@pytest.fixture
def release_dir(test_app_settings: AppSettings) -> Path:
    return test_app_settings.app_release_dir


@pytest.fixture
def pipeline_token(generate_test_jwt) -> str:
    return generate_test_jwt(subject="pipeline", roles=["pipeline"])


def _files(release_dir: Path) -> list[str]:
    """Every file in the release directory, partial ones too; none before it exists."""
    return sorted(path.name for path in release_dir.glob("*"))


class TestAppReleasesApi:
    def test_publish_stores_the_release(
        self, oidc_client, pipeline_token: str, release_dir: Path
    ):
        response = oidc_client.post(
            "/api/app-releases", data=_form("7"), headers=_bearer(pipeline_token)
        )

        assert response.status_code == 201
        assert response.json == {"version_code": 7}
        assert (release_dir / "7.apk").read_bytes() == _APK

    def test_publish_offers_the_release_on_the_update_channel(
        self, oidc_client, pipeline_token: str
    ):
        oidc_client.post(
            "/api/app-releases", data=_form("7"), headers=_bearer(pipeline_token)
        )

        response = oidc_client.get("/updates?action=version")

        assert response.data == b"7"

    def test_publish_needs_a_token(self, oidc_client, release_dir: Path):
        response = oidc_client.post("/api/app-releases", data=_form())

        assert response.status_code == 401
        assert _files(release_dir) == []

    def test_publish_refuses_an_invalid_token(
        self, oidc_client, generate_test_jwt, release_dir: Path
    ):
        token = generate_test_jwt(roles=["pipeline"], invalid_signature=True)

        response = oidc_client.post(
            "/api/app-releases", data=_form(), headers=_bearer(token)
        )

        assert response.status_code == 401
        assert _files(release_dir) == []

    @pytest.mark.parametrize("roles", [["user"], ["admin"], []])
    def test_publish_refuses_a_token_without_pipeline(
        self, oidc_client, generate_test_jwt, release_dir: Path, roles: list[str]
    ):
        token = generate_test_jwt(roles=roles)

        response = oidc_client.post(
            "/api/app-releases", data=_form(), headers=_bearer(token)
        )

        assert response.status_code == 403
        assert _files(release_dir) == []

    def test_publish_refuses_a_version_code_kept_already(
        self, oidc_client, pipeline_token: str, release_dir: Path
    ):
        oidc_client.post(
            "/api/app-releases", data=_form("7"), headers=_bearer(pipeline_token)
        )

        response = oidc_client.post(
            "/api/app-releases",
            data=_form("7", b"PK\x03\x04 another"),
            headers=_bearer(pipeline_token),
        )

        assert response.status_code == 409
        assert response.json["code"] == "RESOURCE_CONFLICT"
        assert (release_dir / "7.apk").read_bytes() == _APK

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param({"apk": (io.BytesIO(_APK), "app.apk")}, id="no version_code"),
            pytest.param({"version_code": "7"}, id="no apk"),
            pytest.param({"version_code": "7", "apk": "PK"}, id="apk not a file"),
            pytest.param(_form("0"), id="version_code 0"),
            pytest.param(_form("-3"), id="version_code negative"),
            pytest.param(_form("seven"), id="version_code not a number"),
            pytest.param(_form("7", b""), id="apk empty"),
        ],
    )
    def test_publish_refuses_an_incomplete_form(
        self,
        oidc_client,
        pipeline_token: str,
        release_dir: Path,
        data: dict[str, Any],
    ):
        response = oidc_client.post(
            "/api/app-releases", data=data, headers=_bearer(pipeline_token)
        )

        assert response.status_code == 400
        assert "error" in response.json
        assert _files(release_dir) == []

    def test_publish_refuses_a_body_that_is_not_a_form(
        self, oidc_client, pipeline_token: str, release_dir: Path
    ):
        response = oidc_client.post(
            "/api/app-releases",
            json={"version_code": 7},
            headers=_bearer(pipeline_token),
        )

        assert response.status_code == 400
        assert response.json["error"] == "Validation failed"
        assert _files(release_dir) == []


class TestAppReleasesApiBodyCap:
    @pytest.fixture
    def test_settings(self, test_settings: Settings) -> Settings:
        return test_settings.model_copy(update={"max_upload_size_mb": 1})

    def test_publish_refuses_a_body_over_the_cap(
        self, oidc_client, pipeline_token: str, release_dir: Path
    ):
        response = oidc_client.post(
            "/api/app-releases",
            data=_form("7", b"PK" + b"\x00" * (2 * 1024 * 1024)),
            headers=_bearer(pipeline_token),
        )

        assert response.status_code == 413
        assert _files(release_dir) == []
