"""Application-specific configuration.

This module implements app-specific configuration that is separate from the
infrastructure configuration in config.py.
"""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import dump_config_for_logging

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Under the backend's git-ignored tmp/, for the dev stack; a deployment sets its volume
_DEFAULT_APP_RELEASE_DIR = _PROJECT_ROOT / "tmp" / "app-releases"


class AppEnvironment(BaseSettings):
    """Raw environment variable loading for app-specific settings."""

    model_config = SettingsConfigDict(
        env_file=_PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_RELEASE_DIR: Path = Field(
        default=_DEFAULT_APP_RELEASE_DIR,
        description="Directory the app's releases are kept in, one APK per version code",
    )


class AppSettings(BaseModel):
    """Application-specific settings.

    Annotate every field that holds a secret ``Annotated[str, Sensitive]``
    (``from app.config import Sensitive``): run.py logs these settings at boot.
    """

    model_config = ConfigDict(from_attributes=True)

    app_release_dir: Path = _DEFAULT_APP_RELEASE_DIR

    def dump_for_logging(self) -> dict[str, str]:
        """Every setting, for the boot log, with the Sensitive ones as ``***``."""
        return dump_config_for_logging(self)

    @classmethod
    def load(
        cls, env: "AppEnvironment | None" = None, flask_env: str = "development"
    ) -> "AppSettings":
        """Load app settings from environment variables."""
        if env is None:
            env = AppEnvironment()
        return cls(app_release_dir=env.APP_RELEASE_DIR)
