"""The app's update channel, outside /api: it answers without sign-in."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, Response, request, send_file

from app.exceptions import RecordNotFoundException
from app.services.app_release_service import AppReleaseService
from app.services.container import ServiceContainer

APK_MIMETYPE = "application/vnd.android.package-archive"

updates_bp = Blueprint("updates", __name__, url_prefix="/updates")


@updates_bp.route("", methods=["GET"])
# No @api.validate: SpecTree cannot pass a send_file() response through, so the
# OpenAPI document describes this route by its docstring alone.
@inject
def get_update(
    app_release_service: AppReleaseService = Provide[
        ServiceContainer.app_release_service
    ],
) -> Any:
    """Answer the app's update check, for the newest release kept.

    ``action=version`` answers its version code as plain text, an empty body
    with none kept; ``action=download`` answers its APK. Any other action, and a
    download with none kept, answers 404.
    """
    action = request.args.get("action")
    latest = app_release_service.latest()

    if action == "version":
        body = "" if latest is None else str(latest.version_code)
        return Response(body, mimetype="text/plain")

    if action == "download":
        if latest is None:
            raise RecordNotFoundException("App release", "to download")
        return send_file(
            latest.path,
            mimetype=APK_MIMETYPE,
            as_attachment=True,
            download_name=latest.path.name,
        )

    raise RecordNotFoundException("Update action", repr(action))
