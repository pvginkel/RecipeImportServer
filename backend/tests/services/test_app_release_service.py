"""Tests of the app's releases, kept in a real directory."""

import io
from pathlib import Path

import pytest

from app.app_config import AppSettings
from app.exceptions import ResourceConflictException, ValidationException
from app.services.app_release_service import KEPT_RELEASES, AppReleaseService


class _CutOffStream(io.RawIOBase):
    """An APK whose reading fails part-way, as a full disk or a cut-off read does."""

    def __init__(self) -> None:
        self._served = False

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: bytearray) -> int:
        if self._served:
            raise OSError("the read was cut off")
        self._served = True
        buffer[:4] = b"PK\x03\x04"
        return 4


def _apk(content: bytes = b"PK\x03\x04 a release") -> io.BytesIO:
    return io.BytesIO(content)


@pytest.fixture
def service(container) -> AppReleaseService:
    return container.app_release_service()


@pytest.fixture
def release_dir(test_app_settings: AppSettings) -> Path:
    return test_app_settings.app_release_dir


class TestAppReleaseService:
    def test_creates_its_directory(self, container, release_dir: Path):
        assert not release_dir.exists()

        container.app_release_service()

        assert release_dir.is_dir()

    def test_latest_is_none_with_none_kept(self, service: AppReleaseService):
        assert service.latest() is None

    def test_publish_stores_the_apk_under_its_version_code(
        self, service: AppReleaseService, release_dir: Path
    ):
        release = service.publish(7, _apk(b"PK\x03\x04 seven"))

        assert release.version_code == 7
        assert release.path == release_dir / "7.apk"
        assert release.path.read_bytes() == b"PK\x03\x04 seven"
        assert sorted(path.name for path in release_dir.iterdir()) == ["7.apk"]

    def test_latest_is_the_highest_version_code(self, service: AppReleaseService):
        for version_code in (9, 12, 10):
            service.publish(version_code, _apk())

        latest = service.latest()

        assert latest is not None
        assert latest.version_code == 12

    def test_publish_refuses_a_version_code_kept_already(
        self, service: AppReleaseService, release_dir: Path
    ):
        service.publish(7, _apk(b"PK\x03\x04 first"))

        with pytest.raises(ResourceConflictException, match="version code 7"):
            service.publish(7, _apk(b"PK\x03\x04 second"))

        assert (release_dir / "7.apk").read_bytes() == b"PK\x03\x04 first"
        assert sorted(path.name for path in release_dir.iterdir()) == ["7.apk"]

    def test_publish_keeps_the_newest_three(
        self, service: AppReleaseService, release_dir: Path
    ):
        for version_code in range(1, 6):
            service.publish(version_code, _apk())

        assert KEPT_RELEASES == 3
        assert sorted(path.name for path in release_dir.iterdir()) == [
            "3.apk",
            "4.apk",
            "5.apk",
        ]

    def test_publish_of_a_release_older_than_the_kept_three_deletes_it(
        self, service: AppReleaseService, release_dir: Path
    ):
        for version_code in (5, 6, 7):
            service.publish(version_code, _apk())

        service.publish(2, _apk())

        assert sorted(path.name for path in release_dir.iterdir()) == [
            "5.apk",
            "6.apk",
            "7.apk",
        ]

    def test_publish_refuses_an_empty_apk(
        self, service: AppReleaseService, release_dir: Path
    ):
        with pytest.raises(ValidationException, match="release 7 .* empty"):
            service.publish(7, _apk(b""))

        assert list(release_dir.iterdir()) == []
        assert service.latest() is None

    def test_publish_leaves_nothing_of_an_upload_that_fails(
        self, service: AppReleaseService, release_dir: Path
    ):
        with pytest.raises(OSError, match="cut off"):
            service.publish(7, _CutOffStream())

        assert list(release_dir.iterdir()) == []
        assert service.latest() is None

    def test_offers_only_files_named_as_releases(
        self, service: AppReleaseService, release_dir: Path
    ):
        for name in (".0a1b.partial", "0.apk", "007.apk", "-3.apk", "x.apk", "8"):
            (release_dir / name).write_bytes(b"PK\x03\x04")

        assert service.latest() is None

        (release_dir / "8.apk").write_bytes(b"PK\x03\x04")
        latest = service.latest()

        assert latest is not None
        assert latest.version_code == 8

    def test_publish_deletes_a_partial_upload_left_behind(
        self, service: AppReleaseService, release_dir: Path
    ):
        (release_dir / ".0a1b.partial").write_bytes(b"PK\x03\x04 half")

        service.publish(7, _apk())

        assert sorted(path.name for path in release_dir.iterdir()) == ["7.apk"]
