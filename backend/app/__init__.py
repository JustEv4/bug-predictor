from __future__ import annotations

import os
import uuid
from typing import Any

from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException

from app.api import api
from app.config import Config
from app.errors import APIError


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Build the API application without loading model files or starting workers."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    configured_origins = os.environ.get("BUGPREDICTOR_CORS_ORIGINS", "")
    app.config["CORS_ORIGINS"] = {
        origin.strip() for origin in configured_origins.split(",") if origin.strip()
    }

    # Optional adapters are injected by later integration tickets. The API contract
    # remains testable without pretending that persistence or inference is available.
    app.extensions["analysis_gateway"] = app.config.get("ANALYSIS_GATEWAY")
    app.extensions["model_status_provider"] = app.config.get("MODEL_STATUS_PROVIDER")
    app.register_blueprint(api)

    @app.before_request
    def assign_request_id() -> None:
        # Always generate a server-owned ID; never trust a caller-supplied value.
        g.request_id = uuid.uuid4().hex

    @app.after_request
    def attach_request_id(response):
        origin = request.headers.get("Origin")
        if origin and origin in app.config["CORS_ORIGINS"]:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Accept"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
            response.headers["Vary"] = "Origin"
        request_id = getattr(g, "request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id
            if response.is_json:
                payload = response.get_json(silent=True)
                if isinstance(payload, dict):
                    payload["request_id"] = request_id
                    response.set_data(app.json.dumps(payload))
        return response

    @app.errorhandler(APIError)
    def handle_api_error(error: APIError):
        payload = {"error": {"code": error.code, "message": error.message}}
        if error.status == 503:
            payload["reason"] = error.code
        return jsonify(payload), error.status

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        status = error.code or 500
        payload = {"error": {"code": f"HTTP_{status}", "message": error.name}}
        if status == 503:
            payload["reason"] = f"HTTP_{status}"
        return jsonify(payload), status

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        # Details stay in server logs; callers receive a stable, non-sensitive error.
        app.logger.exception("Unhandled API exception", exc_info=error)
        return jsonify({"error": {"code": "INTERNAL_ERROR", "message": "Une erreur inattendue est survenue."}}), 500

    return app
