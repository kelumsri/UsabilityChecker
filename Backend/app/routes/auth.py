"""Researcher authentication routes (API-007 through API-010)."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session

from app.db import get_db
from app.extensions import APIError, login_rate_limiter
from app.schemas.validators import get_json_body
from app.security import (
    ensure_csrf_token,
    get_current_researcher,
    hash_password,
    login_required,
    verify_password,
)
from app.services.audit import log_audit_event

bp = Blueprint("auth_api", __name__, url_prefix="/api/v1/auth")


@bp.post("/login")
def login():
    """API-007: Verify researcher credentials and create a secure session."""
    bucket_key = f"login:{request.remote_addr or 'local'}"
    allowed, retry_after = login_rate_limiter.allow(
        bucket_key,
        int(current_app.config["LOGIN_RATE_LIMIT_MAX_ATTEMPTS"]),
        int(current_app.config["LOGIN_RATE_LIMIT_WINDOW_SECONDS"]),
    )
    if not allowed:
        raise APIError(
            code="RATE_LIMITED",
            message=f"Too many login attempts. Please wait {retry_after} seconds before trying again.",
            status_code=429,
        )

    payload = get_json_body()
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    if not username or not password:
        raise APIError("INVALID_CREDENTIALS", "Invalid username or password.", 401)

    conn = get_db()
    row = conn.execute(
        """
        SELECT user_id, username, password_hash, is_active, created_at, last_login_at
        FROM researcher
        WHERE username = ?
        """,
        (username,),
    ).fetchone()

    # Generic error message regardless of whether username exists (SRS §6.2, §13.2).
    if row is None or not row["is_active"] or not verify_password(row["password_hash"], password):
        raise APIError("INVALID_CREDENTIALS", "Invalid username or password.", 401)

    login_rate_limiter.reset(bucket_key)

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "UPDATE researcher SET last_login_at = ? WHERE user_id = ?",
        (now_iso, row["user_id"]),
    )
    log_audit_event(conn, row["user_id"], "LOGIN", "researcher", row["user_id"])
    conn.commit()

    session.clear()
    session.permanent = True
    session["researcher_id"] = row["user_id"]
    session["last_active_ts"] = int(now_dt.timestamp())
    csrf_token = ensure_csrf_token()

    resp = jsonify(
        {
            "data": {
                "user_id": row["user_id"],
                "username": row["username"],
                "created_at": row["created_at"],
                "last_login_at": now_iso,
                "csrf_token": csrf_token,
            }
        }
    )
    resp.headers["X-CSRF-Token"] = csrf_token
    return resp


@bp.post("/logout")
@login_required
def logout():
    """API-008: Invalidate the current researcher session."""
    researcher = get_current_researcher()
    conn = get_db()
    if researcher:
        log_audit_event(conn, researcher["user_id"], "LOGOUT", "researcher", researcher["user_id"])
        conn.commit()
    session.clear()
    return jsonify({"data": {"logged_out": True}})


@bp.get("/me")
@login_required
def me():
    """API-009: Return current researcher profile (never exposes password hash)."""
    researcher = get_current_researcher()
    csrf_token = ensure_csrf_token()
    resp = jsonify({"data": {**researcher, "csrf_token": csrf_token}})
    resp.headers["X-CSRF-Token"] = csrf_token
    return resp


@bp.post("/change-password")
@login_required
def change_password():
    """API-010: Change password after verifying current password."""
    researcher = get_current_researcher()
    payload = get_json_body()
    current_password = str(payload.get("current_password", ""))
    new_password = str(payload.get("new_password", ""))

    if len(new_password) < 8:
        raise APIError(
            "VALIDATION_ERROR",
            "New password must be at least 8 characters long.",
            422,
            [{"field": "new_password", "issue": "min_length_8"}],
        )

    conn = get_db()
    row = conn.execute(
        "SELECT password_hash FROM researcher WHERE user_id = ?",
        (researcher["user_id"],),
    ).fetchone()
    if row is None or not verify_password(row["password_hash"], current_password):
        raise APIError("INVALID_CREDENTIALS", "Current password is incorrect.", 401)

    new_hash = hash_password(new_password)
    conn.execute(
        "UPDATE researcher SET password_hash = ? WHERE user_id = ?",
        (new_hash, researcher["user_id"]),
    )
    log_audit_event(conn, researcher["user_id"], "CHANGE_PASSWORD", "researcher", researcher["user_id"])
    conn.commit()
    return jsonify({"data": {"password_changed": True}})
