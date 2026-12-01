"""Local Swagger UI page with a scoped Content-Security-Policy."""

import base64
import hashlib

_ASSETS = "/api/docs"
# Only the files the page loads; the rest of flask_swagger_ui/dist stays private.
ASSETS = frozenset({"swagger-ui.css", "swagger-ui-bundle.js"})
_INIT_JS = 'SwaggerUIBundle({"url": "/api/openapi.json", "dom_id": "#ui", "validatorUrl": null})'
_INIT_HASH = base64.b64encode(hashlib.sha256(_INIT_JS.encode()).digest()).decode()

DOCS_HTML = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Spotify pipeline API</title>
<link rel="stylesheet" href="{_ASSETS}/swagger-ui.css"></head>
<body><div id="ui"></div>
<script src="{_ASSETS}/swagger-ui-bundle.js"></script>
<script>{_INIT_JS}</script></body></html>"""

# Allows local assets and the single inline init script (by hash).
DOCS_CSP = (
    "default-src 'none'; "
    f"script-src 'self' 'sha256-{_INIT_HASH}'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'"
)
