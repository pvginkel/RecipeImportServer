"""Application-specific configuration.

This module implements app-specific configuration that is separate from the
infrastructure configuration in config.py.
"""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import Sensitive, dump_config_for_logging

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Under the backend's git-ignored tmp/, for the dev stack; a deployment sets its volume
_DEFAULT_APP_RELEASE_DIR = _PROJECT_ROOT / "tmp" / "app-releases"

_DEFAULT_OPENAI_MODEL = "gpt-6-luna"
_DEFAULT_OPENAI_PHOTOS_MODEL = "gpt-6.3-astra"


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
    TRELLO_API_KEY: str | None = Field(
        default=None, description="Trello API key of the service's Trello member"
    )
    TRELLO_TOKEN: str | None = Field(
        default=None, description="Trello token of the service's Trello member"
    )
    TRELLO_BOARD_ID: str | None = Field(
        default=None,
        description="Id of the Trello board the recipe cards go on; no default",
    )
    OPENAI_API_KEY: str | None = Field(
        default=None, description="OpenAI API key the drafts are written with"
    )
    OPENAI_MODEL: str = Field(
        default=_DEFAULT_OPENAI_MODEL,
        description="OpenAI model that writes the drafts from recipe pages",
    )
    OPENAI_PHOTOS_MODEL: str = Field(
        default=_DEFAULT_OPENAI_PHOTOS_MODEL,
        description="OpenAI model that writes the drafts from photos of paper recipes",
    )


class AppSettings(BaseModel):
    """Application-specific settings.

    Annotate every field that holds a secret ``Annotated[str, Sensitive]``
    (``from app.config import Sensitive``): run.py logs these settings at boot.
    """

    model_config = ConfigDict(from_attributes=True)

    app_release_dir: Path = _DEFAULT_APP_RELEASE_DIR
    # Unset (None), the service reaches no board: Trello's readiness check
    # reports it disabled, and what needs the board refuses
    trello_api_key: Annotated[str | None, Sensitive] = None
    trello_token: Annotated[str | None, Sensitive] = None
    trello_board_id: str | None = None
    # Unset (None), the service writes no draft: OpenAI's readiness check
    # reports it disabled, and asking for a draft refuses
    openai_api_key: Annotated[str | None, Sensitive] = None
    openai_model: str = _DEFAULT_OPENAI_MODEL
    openai_photos_model: str = _DEFAULT_OPENAI_PHOTOS_MODEL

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
        # An empty variable, such as an empty secret, is an unset one
        return cls(
            app_release_dir=env.APP_RELEASE_DIR,
            trello_api_key=env.TRELLO_API_KEY or None,
            trello_token=env.TRELLO_TOKEN or None,
            trello_board_id=env.TRELLO_BOARD_ID or None,
            openai_api_key=env.OPENAI_API_KEY or None,
            openai_model=env.OPENAI_MODEL or _DEFAULT_OPENAI_MODEL,
            openai_photos_model=env.OPENAI_PHOTOS_MODEL or _DEFAULT_OPENAI_PHOTOS_MODEL,
        )
