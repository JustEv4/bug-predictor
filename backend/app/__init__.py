from __future__ import annotations

import uuid
from pathlib import Path

from flask import Flask, g, jsonify
from werkzeug.exceptions import HTTPException

from app.api import api, register_error_handlers
from app.config import Config
from app.persistence import initialize_database


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    app.config["DATA_DIR"] = Path(app.config["DATA_DIR"])
    app.config["DATABASE_PATH"] = Path(app.config["DATABASE_PATH"])
    app.config["JOBS_DIR"] = Path(app.config["JOBS_DIR"])
    app.config["MODEL_PATH"] = Path(app.config["MODEL_PATH"])
    app.config["MANIFEST_PATH"] = Path(app.config["MANIFEST_PATH"])
    if test_config and "MAX_REQUEST_BYTES" in test_config:
        request_limit = int(test_config["MAX_REQUEST_BYTES"])
    elif test_config and "MAX_ARCHIVE_BYTES" in test_config:
        request_limit = int(app.config["MAX_ARCHIVE_BYTES"]) + 1_000_000
    else:
        request_limit = int(app.config["MAX_REQUEST_BYTES"])
    app.config["MAX_REQUEST_BYTES"] = request_limit
    if not test_config or test_config.get("MAX_CONTENT_LENGTH") is None:
        app.config["MAX_CONTENT_LENGTH"] = request_limit
    app.config["DATA_DIR"].mkdir(parents=True, exist_ok=True)
    app.config["JOBS_DIR"].mkdir(parents=True, exist_ok=True)
    initialize_database(app.config["DATABASE_PATH"])
    app.register_blueprint(api)
    register_error_handlers(app)

    @app.before_request
    def assign_request_id():
        g.request_id = uuid.uuid4().hex

    @app.after_request
    def attach_request_id(response):
        request_id = getattr(g, "request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id
            if response.is_json:
                payload = response.get_json(silent=True)
                if isinstance(payload, dict):
                    payload["request_id"] = request_id
                    response.set_data(app.json.dumps(payload))
        return response

    @app.errorhandler(Exception)
    def safe_unexpected_error(error):
        if isinstance(error, HTTPException):
            status = error.code or 500
            return jsonify({"error": {"code": f"HTTP_{status}", "message": error.name}}), status
        app.logger.exception("Unhandled application exception", exc_info=error)
        return jsonify({"error": {"code": "INTERNAL_ERROR", "message": "Une erreur inattendue est survenue."}}), 500

    return app
