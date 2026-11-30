"""OpenAPI document + Swagger UI page for the dashboard API (no extra dependency).

The spec is hand-written; tests/test_api_docs.py fails if a route is missing from it.
Swagger UI is loaded from a CDN in the browser, so only the docs page needs a
relaxed Content-Security-Policy.
"""

import base64
import hashlib

_WEEK = {
    "name": "week",
    "in": "query",
    "required": False,
    "description": "Chart date YYYY-MM-DD (must exist in Silver). Defaults to the newest week.",
    "schema": {"type": "string", "format": "date", "example": "2026-11-19"},
}
_ERRORS = {
    "400": {"$ref": "#/components/responses/Error"},
    "404": {"$ref": "#/components/responses/Error"},
    "503": {"$ref": "#/components/responses/Error"},
}


def _get(summary: str, schema: str, *, week: bool = True) -> dict:
    ok = {
        "200": {
            "description": "OK",
            "content": {
                "application/json": {"schema": {"$ref": f"#/components/schemas/{schema}"}}
            },
        }
    }
    op = {"summary": summary, "responses": ok | _ERRORS}
    if week:
        op["parameters"] = [_WEEK]
    return {"get": op}


def _obj(**props) -> dict:
    return {"type": "object", "properties": props}


_INT = {"type": "integer"}
_STR = {"type": "string"}
_NSTR = {"type": "string", "nullable": True}
_NINT = {"type": "integer", "nullable": True}
_WEEKS = {"type": "array", "items": _STR, "description": "Available weeks, newest first"}
_COUNTS = {
    "type": "object",
    "description": "Tracks per mood label",
    "additionalProperties": _INT,
    "example": {"energetic": 8, "tense": 17, "chill": 4, "sad": 4, "unknown": 0},
}

OPENAPI = {
    "openapi": "3.0.3",
    "info": {
        "title": "Spotify pipeline dashboard API",
        "version": "1.0.0",
        "description": "Read-only API over Silver and Gold (schema `music`). "
        "Gold mood is exposed as labels only, never raw audio features.",
    },
    "paths": {
        "/api/health": _get("Process health (does not probe the database)", "Health", week=False),
        "/api/charts": _get("Weekly Global top songs from Silver", "Charts"),
        "/api/coverage": _get("Audio-feature coverage + missing top-N", "Coverage"),
        "/api/movers": _get("All chart rows with rank delta and raw entry status", "Movers"),
        "/api/mood": _get("Mood labels for tracks that have features", "Mood"),
        "/api/mood/history": _get("Mood counts per week, oldest first", "MoodHistory", week=False),
    },
    "components": {
        "responses": {
            "Error": {
                "description": "Error (400 bad week, 404 unknown week, 503 data unavailable)",
                "content": {
                    "application/json": {"schema": _obj(error=_STR)}
                },
            }
        },
        "schemas": {
            "Health": _obj(status=_STR, service=_STR),
            "Charts": _obj(
                week=_NSTR,
                weeks=_WEEKS,
                tracks={"type": "array", "items": {"type": "object"}},
                artists={"type": "array", "items": {"type": "object"}},
            ),
            "Coverage": _obj(
                week=_STR,
                weeks=_WEEKS,
                chartRows=_INT,
                featuresFoundRows=_INT,
                featuresFoundPct={"type": "number", "nullable": True},
                missing={
                    "type": "array",
                    "items": _obj(rank=_INT, trackId=_STR, trackName=_NSTR),
                },
            ),
            "Movers": _obj(
                week=_STR,
                weeks=_WEEKS,
                entryStatusCounts={
                    "type": "object",
                    "description": "Rows per raw entry status (null key = missing)",
                    "additionalProperties": _INT,
                },
                movers={
                    "type": "array",
                    "items": _obj(
                        trackId=_STR,
                        trackName=_NSTR,
                        rank=_INT,
                        previousRank=_NINT,
                        rankDelta=_NINT,
                        entryStatus=_NSTR,
                    ),
                },
            ),
            "Mood": _obj(
                week=_STR,
                weeks=_WEEKS,
                chartRows=_INT,
                featuresFoundRows=_INT,
                counts=_COUNTS,
                tracks={
                    "type": "array",
                    "items": _obj(trackId=_STR, trackName=_NSTR, mood=_STR),
                },
            ),
            "MoodHistory": _obj(
                weeks={
                    "type": "array",
                    "items": _obj(
                        week=_STR, chartRows=_INT, featuresFoundRows=_INT, counts=_COUNTS
                    ),
                }
            ),
        },
    },
}

_CDN = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5"
_INIT_JS = "SwaggerUIBundle({url:'/api/openapi.json',dom_id:'#ui'})"
_INIT_HASH = base64.b64encode(hashlib.sha256(_INIT_JS.encode()).digest()).decode()

DOCS_HTML = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Spotify pipeline API</title>
<link rel="stylesheet" href="{_CDN}/swagger-ui.css"></head>
<body><div id="ui"></div>
<script src="{_CDN}/swagger-ui-bundle.js"></script>
<script>{_INIT_JS}</script></body></html>"""

# Allows only the CDN assets and the single inline init script (by hash).
DOCS_CSP = (
    "default-src 'none'; "
    f"script-src https://cdn.jsdelivr.net 'sha256-{_INIT_HASH}'; "
    "style-src https://cdn.jsdelivr.net 'unsafe-inline'; "
    "img-src data: https://cdn.jsdelivr.net; "
    "connect-src 'self'"
)
