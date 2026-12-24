"""Environment-based configuration for UsabilityCheck."""

from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _as_float(value: str | None, default: float) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _resolve_path(raw: str, default: Path) -> Path:
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else (BASE_DIR / p).resolve()


class Config:
    ENV = os.getenv("FLASK_ENV", "development")
    TESTING = False
    DEBUG = False

    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    DATABASE_PATH = str(
        _resolve_path(
            os.getenv("DATABASE_PATH", "instance/usabilitycheck.db"),
            BASE_DIR / "instance" / "usabilitycheck.db",
        )
    )
    UPLOAD_FOLDER = str(
        _resolve_path(
            os.getenv("UPLOAD_FOLDER", "instance/uploads/logos"),
            BASE_DIR / "instance" / "uploads" / "logos",
        )
    )
    BACKUP_FOLDER = str(
        _resolve_path(
            os.getenv("BACKUP_FOLDER", "instance/backups"),
            BASE_DIR / "instance" / "backups",
        )
    )

    ACTIVE_QUESTIONNAIRE_VERSION = os.getenv("ACTIVE_QUESTIONNAIRE_VERSION", "1.0")
    LOW_SCORE_THRESHOLD = _as_float(os.getenv("LOW_SCORE_THRESHOLD"), 3.0)
    TARGET_SAMPLE_SIZE = _as_int(os.getenv("TARGET_SAMPLE_SIZE"), 150)
    MIN_CONTINGENCY_SAMPLE_SIZE = _as_int(os.getenv("MIN_CONTINGENCY_SAMPLE_SIZE"), 100)
    ALLOW_FREE_TEXT_APP = _as_bool(os.getenv("ALLOW_FREE_TEXT_APP"), True)
    Q20_Q21_REQUIRED = _as_bool(os.getenv("Q20_Q21_REQUIRED"), True)

    SESSION_TIMEOUT_MINUTES = _as_int(os.getenv("SESSION_TIMEOUT_MINUTES"), 60)
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=SESSION_TIMEOUT_MINUTES)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _as_bool(os.getenv("SESSION_COOKIE_SECURE"), False)
    SESSION_COOKIE_NAME = "usabilitycheck_session"

    LOGIN_RATE_LIMIT_MAX_ATTEMPTS = _as_int(os.getenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS"), 10)
    LOGIN_RATE_LIMIT_WINDOW_SECONDS = _as_int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS"), 300)
    PUBLIC_SUBMIT_RATE_LIMIT_MAX = _as_int(os.getenv("PUBLIC_SUBMIT_RATE_LIMIT_MAX"), 30)
    PUBLIC_SUBMIT_RATE_LIMIT_WINDOW_SECONDS = _as_int(
        os.getenv("PUBLIC_SUBMIT_RATE_LIMIT_WINDOW_SECONDS"), 60
    )

    MAX_LOGO_UPLOAD_BYTES = _as_int(os.getenv("MAX_LOGO_UPLOAD_BYTES"), 2 * 1024 * 1024)
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB overall request cap
    ALLOWED_LOGO_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
    ALLOWED_LOGO_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}

    METHOD_VERSION = "1.0"
    STUDY_TITLE = "Mobile Application Usability, User Satisfaction and Continued Usage Intention Survey"
    INSTITUTION_TEXT = "Kingston University London (delivered through ESOFT Metro Campus)"
    ESTIMATED_DURATION = "8-10 minutes"


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _as_bool(os.getenv("SESSION_COOKIE_SECURE"), True)


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    SECRET_KEY = "test-secret-key-not-for-production"
    SESSION_COOKIE_SECURE = False
    CSRF_ENABLED = True
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS = 60
    PUBLIC_SUBMIT_RATE_LIMIT_MAX = 100
    PUBLIC_SUBMIT_RATE_LIMIT_WINDOW_SECONDS = 60
