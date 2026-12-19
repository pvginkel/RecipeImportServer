"""The app's releases: the APKs its update channel serves."""

import logging
import os
import re
import shutil
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from app.exceptions import ResourceConflictException, ValidationException

logger = logging.getLogger(__name__)

# The releases kept: the newest, and two older ones
KEPT_RELEASES = 3

# A release's file name: its version code, a positive integer, and .apk
_RELEASE_NAME = re.compile(r"[1-9][0-9]*\.apk")


@dataclass(frozen=True)
class AppRelease:
    """A kept release of the app."""

    version_code: int
    path: Path


class AppReleaseService:
    """Keeps the app's releases in one directory, ``<version_code>.apk`` each.

    An upload is written to a hidden partial file in that directory and renamed
    into place once complete, so a half-written APK is never offered or counted.
    Publishing keeps the newest three releases and deletes the rest. The
    directory holds nothing else.
    """

    def __init__(self, release_dir: Path) -> None:
        """Keep the releases in release_dir, creating it if it does not exist."""
        self.release_dir = release_dir
        self.release_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def latest(self) -> AppRelease | None:
        """The release with the highest version code, or None with none kept."""
        return max(
            self._releases(), key=lambda release: release.version_code, default=None
        )

    def publish(self, version_code: int, apk: IO[bytes]) -> AppRelease:
        """Store apk as release version_code, then delete all but the newest three.

        Args:
            version_code: The release's version code, a positive integer
            apk: The release's APK, read to its end

        Returns:
            The stored release

        Raises:
            ResourceConflictException: If version_code is kept already; nothing
                is written
            ValidationException: If apk is empty; nothing is kept
        """
        with self._lock:
            path = self._path_of(version_code)
            if path.exists():
                raise ResourceConflictException(
                    "Release", f"version code {version_code}"
                )

            partial = self.release_dir / f".{uuid.uuid4().hex}.partial"
            try:
                with partial.open("xb") as file:
                    shutil.copyfileobj(apk, file)
                    size = file.tell()
                    file.flush()
                    os.fsync(file.fileno())
                if size == 0:
                    raise ValidationException(
                        f"Cannot publish release {version_code} because its APK is empty"
                    )
                partial.rename(path)
            finally:
                # Gone once renamed; still there when the write failed
                partial.unlink(missing_ok=True)

            logger.info("Published app release %d (%d bytes)", version_code, size)
            self._prune()

        return AppRelease(version_code=version_code, path=path)

    def _prune(self) -> None:
        """Delete the releases older than the newest three, and any partial file.

        Runs under the lock, so any partial file is one a process left that
        stopped during an upload.
        """
        releases = sorted(
            self._releases(), key=lambda release: release.version_code, reverse=True
        )
        for release in releases[KEPT_RELEASES:]:
            release.path.unlink()
            logger.info(
                "Deleted app release %d, older than the newest %d",
                release.version_code,
                KEPT_RELEASES,
            )

        for partial in self.release_dir.glob(".*.partial"):
            partial.unlink()
            logger.info("Deleted the partial upload %s", partial.name)

    def _path_of(self, version_code: int) -> Path:
        return self.release_dir / f"{version_code}.apk"

    def _releases(self) -> list[AppRelease]:
        """Every file of the directory named as a release, as _path_of names one."""
        return [
            AppRelease(version_code=int(path.stem), path=path)
            for path in self.release_dir.iterdir()
            if _RELEASE_NAME.fullmatch(path.name)
        ]
