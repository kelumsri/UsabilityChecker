"""UsabilityCheck Flask application factory."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException

from app import db
from app.cli import register_cli
from app.config import DevelopmentConfig, ProductionConfig, TestingConfig
from app.extensions import APIError

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
FRONTEND_DIR = PROJECT_ROOT / "Frontend"

load_dotenv(PROJECT_ROOT / ".env")
load_dotenv()


def _config_from_env(config_name: str | None) -> type:
    name = (config_name or os.getenv("FLASK_ENV", "development")).lower()
    if name == "production":
        return ProductionConfig
    if name == "testing":
        return TestingConfig
    return DevelopmentConfig


def create_app(config_override: dict[str, Any] | type | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(FRONTEND_DIR / "templates"),
        static_folder=str(FRONTEND_DIR / "static"),
        instance_path=str(PROJECT_ROOT / "instance"),
        instance_relative_config=True,
    )

    if config_override is None:
        app.config.from_object(_config_from_env(None))
    elif isinstance(config_override, str):
        app.config.from_object(_config_from_env(config_override))
    elif isinstance(config_override, dict):
        app.config.from_object(_config_from_env(config_override.get("FLASK_ENV")))
        app.config.update(config_override)
    else:
        app.config.from_object(config_override)

    # Register DB teardown and ensure schema/seed exists for file-backed DBs.
    db.init_app(app)
    with app.app_context():
        db.init_db(app)

    # Register blueprints (API + server-rendered HTML pages).
    from app.routes import admin_apps, admin_responses, analytics, auth, exports, pages, public

    app.register_blueprint(public.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(admin_apps.bp)
    app.register_blueprint(admin_responses.bp)
    app.register_blueprint(analytics.bp)
    app.register_blueprint(exports.bp)
    app.register_blueprint(pages.bp)

    register_cli(app)
    _register_error_handlers(app)
    _register_security_headers(app)
    return app


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(APIError)
    def handle_api_error(err: APIError):
        return (
            jsonify(
                {
                    "error": {
                        "code": err.code,
                        "message": err.message,
                        "details": err.details,
                    }
                }
            ),
            err.status_code,
        )

    @app.errorhandler(HTTPException)
    def handle_http_error(err: HTTPException):
        if request.path.startswith("/api/"):
            code_map = {
                400: "BAD_REQUEST",
                401: "UNAUTHORIZED",
                403: "FORBIDDEN",
                404: "NOT_FOUND",
                405: "METHOD_NOT_ALLOWED",
                409: "CONFLICT",
                413: "PAYLOAD_TOO_LARGE",
                422: "VALIDATION_ERROR",
                429: "RATE_LIMITED",
            }
            return (
                jsonify(
                    {
                        "error": {
                            "code": code_map.get(err.code, "HTTP_ERROR"),
                            "message": err.description,
                            "details": [],
                        }
                    }
                ),
                err.code or 500,
            )
        return err

    @app.errorhandler(Exception)
    def handle_unexpected_error(err: Exception):
        app.logger.exception("Unhandled server error on %s", request.path)
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "error": {
                            "code": "INTERNAL_SERVER_ERROR",
                            "message": "An unexpected server error occurred.",
                            "details": [],
                        }
                    }
                ),
                500,
            )
        return ("An unexpected server error occurred.", 500)


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def apply_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/researcher") or request.path.startswith("/api/v1/admin"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
