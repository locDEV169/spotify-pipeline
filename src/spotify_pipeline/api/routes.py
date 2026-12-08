"""HTTP routes, request validation and safe error responses."""

from datetime import date
from importlib.resources import files

from flask import Blueprint, Response, abort, current_app, jsonify, request, send_from_directory

from spotify_pipeline.api import docs
from spotify_pipeline.pipeline.gold import dashboard as gold
from spotify_pipeline.pipeline.silver import dashboard

blueprint = Blueprint("api", __name__, url_prefix="/api")

_SPEC_DIR = files("spotify_pipeline.api")
_SWAGGER_DIR = files("flask_swagger_ui") / "dist"

# Weekly data: a short shared cache is safe. ponytail: 5 min is a guess; tune
# (or move to the CDN) once the public host is chosen.
_CACHE_CONTROL = "public, max-age=300"
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


@blueprint.after_app_request
def _harden(response):
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)  # docs page sets its own CSP
    if request.method == "GET" and response.status_code == 200:
        response.headers["Cache-Control"] = _CACHE_CONTROL
        response.add_etag()
        response.make_conditional(request)
    return response


@blueprint.app_errorhandler(404)
def _not_found(_):
    return jsonify(error="Not found"), 404


@blueprint.app_errorhandler(405)
def _method_not_allowed(_):
    return jsonify(error="Method not allowed"), 405


def _week_arg():
    """(week, error_response): week must be a valid YYYY-MM-DD when given."""
    week = request.args.get("week")
    if week is not None:
        try:
            if date.fromisoformat(week).isoformat() != week:
                raise ValueError
        except ValueError:
            return None, (jsonify(error="week must be a valid YYYY-MM-DD date"), 400)
    return week, None


def _respond(read, *args):
    try:
        return jsonify(read(*args))
    except dashboard.ChartNotFound:
        return jsonify(error="No chart available for this week"), 404
    except Exception as exc:
        # Database exception messages can contain connection details.
        current_app.logger.error("Read failed (%s)", type(exc).__name__)
        return jsonify(
            error="Data is unavailable. Check the backend database connection."
        ), 503


def _weekly(read):
    week, error = _week_arg()
    return error or _respond(read, week)


@blueprint.get("/openapi.json")
def openapi():
    return send_from_directory(_SPEC_DIR, "openapi.json")


@blueprint.get("/docs")
@blueprint.get("/docs/")
def swagger_ui():
    return Response(
        docs.DOCS_HTML,
        mimetype="text/html",
        headers={"Content-Security-Policy": docs.DOCS_CSP},
    )


@blueprint.get("/docs/<asset>")
def swagger_asset(asset):
    if asset not in docs.ASSETS:
        abort(404)
    return send_from_directory(_SWAGGER_DIR, asset)


@blueprint.get("/health")
def health():
    return jsonify(status="ok", service="spotify-pipeline")


@blueprint.get("/charts")
def chart_data():
    week, error = _week_arg()
    # Looked up at call time so tests can patch dashboard.read_chart.
    return error or _respond(dashboard.read_chart, week)


@blueprint.get("/coverage")
def coverage():
    return _weekly(gold.read_coverage)


@blueprint.get("/movers")
def movers():
    return _weekly(gold.read_movers)


@blueprint.get("/mood")
def mood():
    return _weekly(gold.read_mood)


@blueprint.get("/mood/history")
def mood_history():
    return _respond(gold.read_mood_history)


@blueprint.get("/tracks/history")
def track_history():
    return _weekly(gold.read_track_history)
