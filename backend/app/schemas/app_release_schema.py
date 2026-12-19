"""Schemas of the app's release upload."""

from pydantic import BaseModel, ConfigDict, Field
from werkzeug.datastructures import FileStorage


class AppReleaseUploadSchema(BaseModel):
    """A release of the app, as its Jenkins job publishes it: a multipart form."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    version_code: int = Field(
        ...,
        gt=0,
        description="The release's version code, a positive integer: its build number",
        json_schema_extra={"example": 42},
    )
    apk: FileStorage = Field(..., description="The release's APK")


class AppReleaseResponseSchema(BaseModel):
    """A stored release of the app."""

    model_config = ConfigDict(from_attributes=True)

    version_code: int = Field(
        ...,
        description="The release's version code",
        json_schema_extra={"example": 42},
    )
