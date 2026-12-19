"""The app's release upload, for the Jenkins job that builds the app."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify, request
from spectree import Response as SpectreeResponse

from app.schemas.app_release_schema import (
    AppReleaseResponseSchema,
    AppReleaseUploadSchema,
)
from app.schemas.common import ApiErrorResponseSchema
from app.services.app_release_service import AppReleaseService
from app.services.container import ServiceContainer
from app.utils.auth import allow_roles
from app.utils.spectree_config import api

app_releases_bp = Blueprint("app_releases", __name__, url_prefix="/app-releases")


@app_releases_bp.route("", methods=["POST"])
@allow_roles("pipeline")
# No form= here: the handler validates the form, because SpecTree's own answer
# to an invalid one holds the uploaded file, which it cannot serialize.
@api.validate(
    resp=SpectreeResponse(
        HTTP_201=AppReleaseResponseSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_413=ApiErrorResponseSchema,
    ),
)
@inject
def publish_app_release(
    app_release_service: AppReleaseService = Provide[
        ServiceContainer.app_release_service
    ],
) -> Any:
    """Publish a release of the app, which the update channel then offers.

    A multipart form of ``version_code``, the release's version code, a positive
    integer, and ``apk``, the file. The newest three releases are kept. A
    version code kept already answers 409.
    """
    upload = AppReleaseUploadSchema.model_validate(
        {**request.form.to_dict(), **request.files.to_dict()}
    )
    release = app_release_service.publish(upload.version_code, upload.apk.stream)
    response = AppReleaseResponseSchema(version_code=release.version_code)
    return jsonify(response.model_dump(mode="json")), 201
