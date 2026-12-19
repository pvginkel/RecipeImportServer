"""Tests of the service container's role configuration: who may call what.

The auth hook guards every route of the API blueprint: a holder of the
service's user role may call each, but for the release upload, which answers a
holder of pipeline alone (tests/api/test_app_releases.py).
"""

import pytest

from app.config import Settings


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestServiceContainer:
    def test_a_read_route_answers_a_holder_of_user(
        self, oidc_client, generate_test_jwt
    ):
        token = generate_test_jwt(roles=["user"])

        response = oidc_client.get("/api/ui-setup", headers=_bearer(token))

        assert response.status_code == 200

    def test_a_write_route_answers_a_holder_of_user(
        self, oidc_client, generate_test_jwt
    ):
        token = generate_test_jwt(roles=["user"])

        response = oidc_client.post(
            "/api/tasks/no-such-task/cancel", headers=_bearer(token)
        )

        # Past the gate: the task does not exist
        assert response.status_code == 404

    @pytest.mark.parametrize(
        ("method", "path"),
        [("get", "/api/ui-setup"), ("post", "/api/tasks/no-such-task/cancel")],
    )
    @pytest.mark.parametrize("roles", [["pipeline"], ["admin"], []])
    def test_a_route_refuses_a_token_without_user(
        self, oidc_client, generate_test_jwt, method: str, path: str, roles
    ):
        token = generate_test_jwt(roles=roles)

        response = getattr(oidc_client, method)(path, headers=_bearer(token))

        assert response.status_code == 403

    @pytest.mark.parametrize(
        ("method", "path"),
        [("get", "/api/ui-setup"), ("post", "/api/tasks/no-such-task/cancel")],
    )
    def test_a_route_needs_a_token(self, oidc_client, method: str, path: str):
        response = getattr(oidc_client, method)(path)

        assert response.status_code == 401

    def test_a_route_refuses_an_invalid_token(self, oidc_client, generate_test_jwt):
        token = generate_test_jwt(roles=["user"], expired=True)

        response = oidc_client.get("/api/ui-setup", headers=_bearer(token))

        assert response.status_code == 401

    def test_the_sign_in_routes_check_no_role(self, oidc_client, generate_test_jwt):
        oidc_client.set_cookie("access_token", generate_test_jwt(roles=["pipeline"]))

        response = oidc_client.get("/api/auth/logout")

        assert response.status_code == 302

    def test_the_openapi_document_needs_no_token(self, oidc_client):
        response = oidc_client.get("/api/docs/openapi.json")

        assert response.status_code == 200


class TestServiceContainerOnPrd:
    @pytest.fixture
    def test_settings(self, test_settings: Settings) -> Settings:
        return test_settings.model_copy(update={"stage": "prd"})

    def test_the_testing_endpoints_refuse_every_call(
        self, oidc_client, generate_test_jwt
    ):
        token = generate_test_jwt(roles=["user"])

        response = oidc_client.post(
            "/api/testing/auth/session",
            json={"subject": "someone", "roles": ["user"]},
            headers=_bearer(token),
        )

        assert response.status_code == 400
        assert response.json["code"] == "ROUTE_NOT_AVAILABLE"
