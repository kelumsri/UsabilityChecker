"""Public REST API routes (API-001 through API-006)."""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_from_directory

from app.db import get_db
from app.extensions import APIError, submit_rate_limiter
from app.schemas.validators import get_json_body
from app.services.survey import load_active_questionnaire, submit_evaluation
from migrations.seed_questions import APP_CATEGORIES, LIKERT_LABELS, SUGGESTED_THEMES

bp = Blueprint("public_api", __name__, url_prefix="/api/v1")


def _serialize_public_app(row: object) -> dict:
    logo_url = f"/api/v1/apps/{row['app_id']}/logo" if row["logo_path"] else None
    return {
        "app_id": row["app_id"],
        "name": row["name"],
        "category": row["category"],
        "description": row["description"],
        "logo_url": logo_url,
        "has_logo": bool(row["logo_path"]),
    }


@bp.get("/health")
def health():
    """API-006: Basic service health check without exposing secrets or DB contents."""
    db_ok = False
    try:
        conn = get_db()
        conn.execute("SELECT 1").fetchone()
        db_ok = True
    except Exception:
        db_ok = False
    status = "ok" if db_ok else "degraded"
    return jsonify({"data": {"status": status, "database": "connected" if db_ok else "unavailable"}}), (
        200 if db_ok else 503
    )


@bp.get("/public/config")
def public_config():
    """API-001: Public study title, consent text version, categories, and availability."""
    conn = get_db()
    active_count = conn.execute("SELECT COUNT(*) AS cnt FROM app WHERE is_active = 1").fetchone()["cnt"]
    return jsonify(
        {
            "data": {
                "study_title": current_app.config["STUDY_TITLE"],
                "institution": current_app.config["INSTITUTION_TEXT"],
                "estimated_duration": current_app.config["ESTIMATED_DURATION"],
                "questionnaire_version": current_app.config["ACTIVE_QUESTIONNAIRE_VERSION"],
                "consent_text_version": "1.0",
                "minimum_age": 18,
                "survey_available": active_count > 0,
                "active_app_count": int(active_count),
                "allow_free_text_app": bool(current_app.config["ALLOW_FREE_TEXT_APP"]),
                "q20_q21_required": bool(current_app.config["Q20_Q21_REQUIRED"]),
                "categories": APP_CATEGORIES,
                "likert_labels": LIKERT_LABELS,
                "suggested_themes": SUGGESTED_THEMES,
                "privacy_notice": (
                    "Participation is voluntary and anonymous. No names, email addresses, "
                    "phone numbers, or device identifiers are collected. You may stop at any "
                    "time before submitting. Because submissions are anonymous, an individual "
                    "response cannot be identified for withdrawal after submission."
                ),
            }
        }
    )


@bp.get("/apps")
def list_public_apps():
    """API-002: List active applications available for respondent evaluation."""
    category = request.args.get("category")
    conn = get_db()
    if category and category.strip():
        rows = conn.execute(
            """
            SELECT app_id, name, category, description, logo_path
            FROM app
            WHERE is_active = 1 AND category = ?
            ORDER BY name COLLATE NOCASE ASC
            """,
            (category.strip(),),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT app_id, name, category, description, logo_path
            FROM app
            WHERE is_active = 1
            ORDER BY name COLLATE NOCASE ASC
            """
        ).fetchall()

    return jsonify({"data": [_serialize_public_app(r) for r in rows]})


@bp.get("/apps/<int:app_id>")
def get_public_app(app_id: int):
    """API-003: Return public-safe details for one active app."""
    conn = get_db()
    row = conn.execute(
        """
        SELECT app_id, name, category, description, logo_path
        FROM app
        WHERE app_id = ? AND is_active = 1
        """,
        (app_id,),
    ).fetchone()
    if row is None:
        raise APIError("NOT_FOUND", "Active application not found.", 404)
    return jsonify({"data": _serialize_public_app(row)})


@bp.get("/apps/<int:app_id>/logo")
def get_app_logo(app_id: int):
    """Serve an uploaded logo file safely from outside the public static directory."""
    conn = get_db()
    row = conn.execute("SELECT logo_path FROM app WHERE app_id = ?", (app_id,)).fetchone()
    if row is None or not row["logo_path"]:
        raise APIError("NOT_FOUND", "Logo not found.", 404)
    safe_name = Path(row["logo_path"]).name
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    target = Path(upload_dir) / safe_name
    if not target.is_file():
        raise APIError("NOT_FOUND", "Logo file is missing.", 404)
    response = send_from_directory(upload_dir, safe_name, as_attachment=False)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.get("/questionnaire")
def get_questionnaire():
    """API-004: Return active questionnaire version, sections, questions, and Likert labels."""
    conn = get_db()
    version = current_app.config["ACTIVE_QUESTIONNAIRE_VERSION"]
    data = load_active_questionnaire(conn, version)
    return jsonify({"data": data})


@bp.post("/responses")
def create_response():
    """API-005: Validate consent/eligibility and submit evaluation transactionally."""
    # Transient in-memory rate-limit key (never stored in the research database).
    bucket_key = f"submit:{request.remote_addr or 'local'}"
    allowed, retry_after = submit_rate_limiter.allow(
        bucket_key,
        int(current_app.config["PUBLIC_SUBMIT_RATE_LIMIT_MAX"]),
        int(current_app.config["PUBLIC_SUBMIT_RATE_LIMIT_WINDOW_SECONDS"]),
    )
    if not allowed:
        raise APIError(
            code="RATE_LIMITED",
            message=f"Too many submissions. Please wait {retry_after} seconds and try again.",
            status_code=429,
        )

    payload = get_json_body()
    conn = get_db()
    result = submit_evaluation(
        conn=conn,
        payload=payload,
        active_version=current_app.config["ACTIVE_QUESTIONNAIRE_VERSION"],
        allow_free_text_app=bool(current_app.config["ALLOW_FREE_TEXT_APP"]),
    )
    status = 200 if result.get("duplicate_prevented") else 201
    return jsonify({"data": result}), status
