"""Authentication, CSRF protection, upload validation, and session helpers."""

from __future__ import annotations

import functools
import hmac
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from flask import current_app, g, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import get_db
from app.extensions import APIError


def hash_password(password: str) -> str:
    """Hash passwords using Werkzeug (scrypt by default)."""
    return generate_password_hash(password, method="scrypt")


def verify_password(password_hash: str, password: str) -> bool:
    return check_password_hash(password_hash, password)


def ensure_csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def verify_csrf_token() -> None:
    """Enforce CSRF token for cookie-authenticated state-changing requests."""
    if not current_app.config.get("CSRF_ENABLED", True):
        return
    expected = session.get("csrf_token")
    provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not expected or not provided or not hmac.compare_digest(expected, provided):
        raise APIError(
            code="CSRF_INVALID",
            message="Missing or invalid CSRF token.",
            status_code=403,
        )


def _touch_or_expire_session() -> dict[str, Any] | None:
    user_id = session.get("researcher_id")
    if not user_id:
        return None

    timeout_seconds = int(current_app.config.get("SESSION_TIMEOUT_MINUTES", 60)) * 60
    last_active = session.get("last_active_ts")
    now_ts = int(datetime.now(timezone.utc).timestamp())
    if last_active is not None and (now_ts - int(last_active)) > timeout_seconds:
        session.clear()
        return None

    conn = get_db()
    row = conn.execute(
        """
        SELECT user_id, username, created_at, last_login_at, is_active
        FROM researcher
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    if row is None or not row["is_active"]:
        session.clear()
        return None

    session["last_active_ts"] = now_ts
    return {
        "user_id": row["user_id"],
        "username": row["username"],
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
    }


def get_current_researcher() -> dict[str, Any] | None:
    if hasattr(g, "_current_researcher"):
        return g._current_researcher
    researcher = _touch_or_expire_session()
    g._current_researcher = researcher
    return researcher


def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated researcher session and CSRF on mutating requests."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        researcher = get_current_researcher()
        if researcher is None:
            raise APIError(
                code="UNAUTHORIZED",
                message="Authentication is required to access this resource.",
                status_code=401,
            )
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            verify_csrf_token()
        return fn(*args, **kwargs)

    return wrapper


def _detect_image_type(header: bytes) -> tuple[str, str] | None:
    """Validate actual image magic bytes instead of trusting file extensions."""
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def validate_and_save_logo(file_storage: Any, upload_dir: str) -> str:
    """Validate image extension, MIME type, magic bytes, and size, then store safely."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        raise APIError("VALIDATION_ERROR", "No logo file provided.", 422)

    filename = str(file_storage.filename)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed_exts = current_app.config["ALLOWED_LOGO_EXTENSIONS"]
    allowed_mimes = current_app.config["ALLOWED_LOGO_MIME_TYPES"]
    max_bytes = int(current_app.config["MAX_LOGO_UPLOAD_BYTES"])

    if ext not in allowed_exts:
        raise APIError(
            "VALIDATION_ERROR",
            f"Unsupported logo file type. Allowed types: {', '.join(sorted(allowed_exts))}.",
            422,
            [{"field": "logo", "issue": "invalid_extension"}],
        )

    mimetype = (file_storage.mimetype or "").lower()
    if mimetype not in allowed_mimes:
        raise APIError(
            "VALIDATION_ERROR",
            "Unsupported logo MIME type.",
            422,
            [{"field": "logo", "issue": "invalid_mime_type"}],
        )

    data = file_storage.read(max_bytes + 1)
    if len(data) == 0:
        raise APIError("VALIDATION_ERROR", "Uploaded logo file is empty.", 422)
    if len(data) > max_bytes:
        raise APIError(
            "VALIDATION_ERROR",
            f"Logo file exceeds the maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
            422,
            [{"field": "logo", "issue": "file_too_large"}],
        )

    detected = _detect_image_type(data[:16])
    if detected is None:
        raise APIError(
            "VALIDATION_ERROR",
            "Uploaded file content is not a valid PNG, JPEG, or WebP image.",
            422,
            [{"field": "logo", "issue": "invalid_signature"}],
        )
    safe_ext, _ = detected

    target_dir = Path(upload_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"logo_{secrets.token_hex(12)}.{safe_ext}"
    (target_dir / safe_name).write_bytes(data)
    return safe_name


def remove_logo_file(logo_filename: str | None, upload_dir: str) -> None:
    if not logo_filename:
        return
    safe_name = Path(logo_filename).name
    target = Path(upload_dir) / safe_name
    if target.is_file():
        try:
            target.unlink()
        except OSError:
            pass
