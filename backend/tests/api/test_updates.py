"""Tests of the app's update channel."""

import io

import pytest

from app.services.app_release_service import AppReleaseService


def _publish(service: AppReleaseService, version_code: int) -> bytes:
    content = f"PK\x03\x04 release {version_code}".encode()
    service.publish(version_code, io.BytesIO(content))
    return content


class TestUpdatesApi:
    def test_version_is_empty_with_none_kept(self, client):
        response = client.get("/updates?action=version")

        assert response.status_code == 200
        assert response.mimetype == "text/plain"
        assert response.data == b""

    def test_version_is_the_highest_kept(self, client, container):
        service = container.app_release_service()
        for version_code in (9, 12, 10):
            _publish(service, version_code)

        response = client.get("/updates?action=version")

        assert response.status_code == 200
        assert response.mimetype == "text/plain"
        assert response.data == b"12"

    def test_download_answers_the_newest_apk(self, client, container):
        service = container.app_release_service()
        _publish(service, 9)
        newest = _publish(service, 12)

        response = client.get("/updates?action=download")

        assert response.status_code == 200
        assert response.mimetype == "application/vnd.android.package-archive"
        assert response.headers["Content-Disposition"] == "attachment; filename=12.apk"
        assert response.data == newest

    def test_download_with_none_kept_is_404(self, client):
        response = client.get("/updates?action=download")

        assert response.status_code == 404
        assert response.json["code"] == "RECORD_NOT_FOUND"

    @pytest.mark.parametrize("query", ["?action=latest", "?action=", ""])
    def test_any_other_action_is_404(self, client, container, query: str):
        _publish(container.app_release_service(), 7)

        response = client.get(f"/updates{query}")

        assert response.status_code == 404
        assert response.json["code"] == "RECORD_NOT_FOUND"

    def test_needs_no_sign_in(self, oidc_client, oidc_app):
        content = _publish(oidc_app.container.app_release_service(), 7)

        version = oidc_client.get("/updates?action=version")
        download = oidc_client.get("/updates?action=download")

        assert version.status_code == 200
        assert version.data == b"7"
        assert download.status_code == 200
        assert download.data == content
