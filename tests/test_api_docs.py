"""Swagger/OpenAPI docs stay in sync with the real routes."""

import pytest
from openapi_spec_validator import validate

from conftest import documented_content, validate_against
from spotify_pipeline.api import create_app, docs
from spotify_pipeline.pipeline.gold import dashboard as gold
from spotify_pipeline.pipeline.silver import dashboard

DOCS_ENDPOINTS = {"api.openapi", "api.swagger_ui", "api.swagger_asset"}


@pytest.fixture
def app():
    app = create_app()
    app.testing = True
    return app


@pytest.fixture
def no_database(monkeypatch):
    def fail():
        pytest.fail("docs must not access the database")

    monkeypatch.setattr(dashboard, "connect_postgres", fail)
    monkeypatch.setattr(gold, "connect_postgres", fail)


def test_every_api_route_is_documented(app, openapi_spec):
    routes = {
        rule.rule
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api/") and rule.endpoint not in DOCS_ENDPOINTS
    }
    assert routes == set(openapi_spec["paths"])


def test_spec_is_valid_and_examples_match_schemas(openapi_spec):
    validate(openapi_spec)
    for path in openapi_spec["paths"].values():
        for response in path["get"]["responses"].values():
            content = documented_content(openapi_spec, response)
            examples = [item["value"] for item in content.get("examples", {}).values()]
            if "example" in content:
                examples.append(content["example"])
            assert examples, "every documented response needs an example"
            for example in examples:
                validate_against(openapi_spec, content["schema"], example)


def test_served_spec_matches_package_file(app, openapi_spec):
    assert app.test_client().get("/api/openapi.json").json == openapi_spec


def test_week_parameter_is_not_prefilled(openapi_spec):
    # Swagger UI fills "Try it out" with an example, which would hide the latest-week default.
    week = openapi_spec["components"]["parameters"]["Week"]
    assert "example" not in week and "example" not in week["schema"]


def test_swagger_ui_page_has_scoped_csp(app):
    response = app.test_client().get("/api/docs")
    assert response.status_code == 200
    assert b"swagger-ui-bundle.js" in response.data
    assert b'"validatorUrl": null' in response.data
    csp = response.headers["Content-Security-Policy"]
    assert "'sha256-" in csp
    assert "'unsafe-inline'" not in csp.split("style-src")[0]  # never for scripts
    # JSON endpoints keep the strict policy.
    health = app.test_client().get("/api/health")
    assert health.headers["Content-Security-Policy"] == "default-src 'none'"


def test_inline_init_script_matches_csp_hash():
    assert docs._INIT_JS in docs.DOCS_HTML
    assert docs._INIT_HASH in docs.DOCS_CSP


@pytest.mark.parametrize("path", ["/api/docs", "/api/docs/", "/api/openapi.json"])
def test_docs_have_one_handler(app, no_database, path):
    assert sum(rule.rule == path for rule in app.url_map.iter_rules()) == 1
    assert app.test_client().get(path).status_code == 200


def test_docs_work_outside_repo(app, no_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    client = app.test_client()
    assert client.get("/api/openapi.json").status_code == 200
    for asset in docs.ASSETS:
        assert asset.encode() in client.get("/api/docs").data
        assert client.get(f"/api/docs/{asset}").status_code == 200


@pytest.mark.parametrize(
    "asset", ["index.css", "oauth2-redirect.html", "LICENSE", "../__init__.py", "..%2F__init__.py"]
)
def test_only_used_swagger_assets_are_served(app, asset):
    response = app.test_client().get(f"/api/docs/{asset}")
    assert response.status_code == 404
    assert response.json == {"error": "Not found"}
