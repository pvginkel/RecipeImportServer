"""App-specific startup hooks.

Hook points called by create_app():
  - create_container()
  - register_blueprints()
  - register_error_handlers()
  - register_root_blueprints()

Hook points called by CLI command handlers:
  - register_cli_commands()
  - post_migration_hook()
  - load_test_data_hook()
"""

from __future__ import annotations

import logging

import click
from flask import Blueprint, Flask
from flask.wrappers import Response

from app.exceptions import NotConfiguredException, PayloadTooLargeException
from app.services.container import ServiceContainer
from app.utils.flask_error_handlers import build_error_response

logger = logging.getLogger(__name__)


def create_container() -> ServiceContainer:
    """Create and configure the application's service container."""
    return ServiceContainer()


def register_blueprints(api_bp: Blueprint, app: Flask) -> None:
    """Register all app-specific blueprints on api_bp (under /api prefix)."""
    # Flask refuses a child blueprint once api_bp is registered on an app, and
    # api_bp is a module-level singleton the suite registers on an app per
    # test: register the children once.
    if not api_bp._got_registered_once:
        from app.api.app_releases import app_releases_bp
        from app.api.board import board_bp
        from app.api.cards import cards_bp
        from app.api.drafts import drafts_bp

        api_bp.register_blueprint(app_releases_bp)
        api_bp.register_blueprint(board_bp)
        api_bp.register_blueprint(cards_bp)
        api_bp.register_blueprint(drafts_bp)


def register_error_handlers(app: Flask) -> None:
    """Register app-specific error handlers."""

    @app.errorhandler(NotConfiguredException)
    def handle_not_configured(error: NotConfiguredException) -> tuple[Response, int]:
        logger.warning("Not configured: %s", error.message)
        return build_error_response(
            error.message,
            {"message": "The service is not configured for this operation"},
            code=error.error_code,
            status_code=503,
        )

    @app.errorhandler(PayloadTooLargeException)
    def handle_payload_too_large(
        error: PayloadTooLargeException,
    ) -> tuple[Response, int]:
        logger.warning("Payload too large: %s", error.message)
        return build_error_response(
            error.message,
            {"message": "The request carries more than the service takes"},
            code=error.error_code,
            status_code=413,
        )


def register_root_blueprints(app: Flask) -> None:
    """Register app-specific blueprints directly on the app (not under /api prefix).

    Use this for internal endpoints, WebSocket handlers, or other routes
    that should not be nested under the /api URL prefix.
    """
    from app.api.updates import updates_bp

    app.register_blueprint(updates_bp)


def register_cli_commands(cli: click.Group) -> None:
    """Register app-specific CLI commands."""
    pass


def post_migration_hook(app: Flask) -> None:
    """Run after database migrations (e.g., sync master data)."""
    pass


def load_test_data_hook(app: Flask) -> None:
    """Load test fixtures after database recreation."""
    pass
