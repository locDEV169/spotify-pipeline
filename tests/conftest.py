import json
from importlib.resources import files

import pytest
from openapi_schema_validator import OAS30Validator


@pytest.fixture(scope="session")
def openapi_spec():
    return json.loads((files("spotify_pipeline.api") / "openapi.json").read_text(encoding="utf-8"))


def documented_content(spec, response):
    """Resolve a response object (or its $ref) to its application/json content."""
    if "$ref" in response:
        response = spec["components"]["responses"][response["$ref"].split("/")[-1]]
    return response["content"]["application/json"]


def validate_against(spec, schema, value):
    OAS30Validator(
        {**schema, "components": spec["components"]},
        format_checker=OAS30Validator.FORMAT_CHECKER,
    ).validate(value)


@pytest.fixture
def contract(openapi_spec):
    """check(path, response): the body matches the documented schema for its status."""

    def check(path, response):
        documented = openapi_spec["paths"][path]["get"]["responses"][str(response.status_code)]
        schema = documented_content(openapi_spec, documented)["schema"]
        validate_against(openapi_spec, schema, response.json)

    return check
