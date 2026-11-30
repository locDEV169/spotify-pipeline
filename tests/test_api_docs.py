"""Swagger/OpenAPI docs stay in sync with the real routes."""

import pytest

from spotify_pipeline.api import create_app


@pytest.fixture
def client():
    app = create_app()
    app.testing = True
    return app


def test_every_api_route_is_documented(client):
    routes = {
        rule.rule
        for rule in client.url_map.iter_rules()
        if rule.rule.startswith("/api/") and rule.endpoint != "api.openapi"
        and rule.endpoint != "api.swagger_ui"
    }
    spec = client.test_client().get("/api/openapi.json").json
    assert routes == set(spec["paths"])


def test_swagger_ui_page_has_scoped_csp(client):
    response = client.test_client().get("/api/docs")
    assert response.status_code == 200
    assert b"swagger-ui-bundle.js" in response.data
    csp = response.headers["Content-Security-Policy"]
    assert "'sha256-" in csp
    assert "'unsafe-inline'" not in csp.split("style-src")[0]  # never for scripts
    # JSON endpoints keep the strict policy.
    health = client.test_client().get("/api/health")
    assert health.headers["Content-Security-Policy"] == "default-src 'none'"


def test_inline_init_script_matches_csp_hash(client):
    from spotify_pipeline.api import docs

    assert docs._INIT_JS in docs.DOCS_HTML
    assert docs._INIT_HASH in docs.DOCS_CSP
