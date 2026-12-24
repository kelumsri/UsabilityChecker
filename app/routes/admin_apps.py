"""Researcher app catalogue management routes (API-011 through API-017)."""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request

from app.db import get_db
from app.extensions import APIError
from app.schemas.validators import get_json_body, parse_pagination, validate_app_payload
from app.security import (
    get_current_researcher,
    login_required,
    remove_logo_file,
    validate_and_save_logo,
)
from app.services.audit import log_audit_event

bp = Blueprint("admin_apps_api", __name__, url_prefix="/api/v1/admin/apps")


def _serialize_admin_app(row: object) -> dict:
    return {
        "app_id": row["app_id"],
        "name": row["name"],
        "category": row["category"],
        "description": row["description"],
        "logo_url": f"/api/v1/apps/{row['app_id']}/logo" if row["logo_path"] else None,
        "has_logo": bool(row["logo_path"]),
        "is_active": bool(row["is_active"]),
        "response_count": int(row["response_count"]) if "response_count" in row.keys() else 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@bp.get("")
@login_required
def list_admin_apps():
    """API-011: List all apps including inactive with search and pagination."""
    page, per_page = parse_pagination(request.args)
    search = str(request.args.get("search", "")).strip()
    include_inactive = str(request.args.get("include_inactive", "true")).lower() != "false"
    category = str(request.args.get("category", "")).strip()

    clauses: list[str] = []
    params: list[object] = []
    if not include_inactive:
        clauses.append("a.is_active = 1")
    if search:
        clauses.append("(a.name LIKE ? OR a.category LIKE ? OR COALESCE(a.description, '') LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like, like])
    if category:
        clauses.append("a.category = ?")
        params.append(category)

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    conn = get_db()
    total = int(conn.execute(f"SELECT COUNT(*) AS cnt FROM app a {where_sql}", params).fetchone()["cnt"])
    offset = (page - 1) * per_page

    rows = conn.execute(
        f"""
        SELECT a.app_id, a.name, a.category, a.description, a.logo_path,
               a.is_active, a.created_at, a.updated_at,
               COUNT(r.response_id) AS response_count
        FROM app a
        LEFT JOIN response r ON r.app_id = a.app_id
        {where_sql}
        GROUP BY a.app_id
        ORDER BY a.is_active DESC, a.name COLLATE NOCASE ASC
        LIMIT ? OFFSET ?
        """,
        (*params, per_page, offset),
    ).fetchall()

    return jsonify(
        {
            "data": [_serialize_admin_app(r) for r in rows],
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "pages": max(1, math.ceil(total / per_page)) if total > 0 else 1,
            },
        }
    )


@bp.post("")
@login_required
def create_app():
    """API-012: Create a new mobile application record."""
    data = validate_app_payload(get_json_body())
    now = _now_iso()
    researcher = get_current_researcher()
    conn = get_db()
    try:
        cursor = conn.execute(
            """
            INSERT INTO app (name, category, description, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (data["name"], data["category"], data["description"], data["is_active"], now, now),
        )
        app_id = int(cursor.lastrowid)
        log_audit_event(conn, researcher["user_id"], "CREATE_APP", "app", app_id, f"name={data['name']}")
        conn.commit()
    except sqlite3.IntegrityError:
        raise APIError(
            "CONFLICT",
            f"An application named '{data['name']}' already exists.",
            409,
            [{"field": "name", "issue": "already_exists"}],
        )

    row = conn.execute(
        """
        SELECT a.*, 0 AS response_count FROM app a WHERE a.app_id = ?
        """,
        (app_id,),
    ).fetchone()
    return jsonify({"data": _serialize_admin_app(row)}), 201


@bp.get("/<int:app_id>")
@login_required
def get_admin_app(app_id: int):
    """API-013: Get full details for one app."""
    conn = get_db()
    row = conn.execute(
        """
        SELECT a.*, COUNT(r.response_id) AS response_count
        FROM app a
        LEFT JOIN response r ON r.app_id = a.app_id
        WHERE a.app_id = ?
        GROUP BY a.app_id
        """,
        (app_id,),
    ).fetchone()
    if row is None:
        raise APIError("NOT_FOUND", "Application not found.", 404)
    return jsonify({"data": _serialize_admin_app(row)})


@bp.put("/<int:app_id>")
@login_required
def update_app(app_id: int):
    """API-014: Update editable app fields."""
    data = validate_app_payload(get_json_body())
    researcher = get_current_researcher()
    conn = get_db()
    existing = conn.execute("SELECT app_id FROM app WHERE app_id = ?", (app_id,)).fetchone()
    if existing is None:
        raise APIError("NOT_FOUND", "Application not found.", 404)

    now = _now_iso()
    try:
        conn.execute(
            """
            UPDATE app
            SET name = ?, category = ?, description = ?, is_active = ?, updated_at = ?
            WHERE app_id = ?
            """,
            (data["name"], data["category"], data["description"], data["is_active"], now, app_id),
        )
        log_audit_event(conn, researcher["user_id"], "UPDATE_APP", "app", app_id, f"name={data['name']}")
        conn.commit()
    except sqlite3.IntegrityError:
        raise APIError(
            "CONFLICT",
            f"An application named '{data['name']}' already exists.",
            409,
            [{"field": "name", "issue": "already_exists"}],
        )

    row = conn.execute(
        """
        SELECT a.*, COUNT(r.response_id) AS response_count
        FROM app a
        LEFT JOIN response r ON r.app_id = a.app_id
        WHERE a.app_id = ?
        GROUP BY a.app_id
        """,
        (app_id,),
    ).fetchone()
    return jsonify({"data": _serialize_admin_app(row)})


@bp.patch("/<int:app_id>/status")
@login_required
def set_app_status(app_id: int):
    """API-015: Activate or deactivate an app while preserving historic responses."""
    payload = get_json_body()
    if "is_active" not in payload or not isinstance(payload["is_active"], bool):
        raise APIError(
            "VALIDATION_ERROR",
            "Field 'is_active' must be a boolean.",
            422,
            [{"field": "is_active", "issue": "required_boolean"}],
        )
    new_active = 1 if payload["is_active"] else 0
    researcher = get_current_researcher()
    conn = get_db()
    existing = conn.execute("SELECT app_id FROM app WHERE app_id = ?", (app_id,)).fetchone()
    if existing is None:
        raise APIError("NOT_FOUND", "Application not found.", 404)

    now = _now_iso()
    conn.execute(
        "UPDATE app SET is_active = ?, updated_at = ? WHERE app_id = ?",
        (new_active, now, app_id),
    )
    log_audit_event(
        conn,
        researcher["user_id"],
        "ACTIVATE_APP" if new_active else "DEACTIVATE_APP",
        "app",
        app_id,
    )
    conn.commit()

    row = conn.execute(
        """
        SELECT a.*, COUNT(r.response_id) AS response_count
        FROM app a
        LEFT JOIN response r ON r.app_id = a.app_id
        WHERE a.app_id = ?
        GROUP BY a.app_id
        """,
        (app_id,),
    ).fetchone()
    return jsonify({"data": _serialize_admin_app(row)})


@bp.post("/<int:app_id>/logo")
@login_required
def upload_app_logo(app_id: int):
    """API-016: Upload or replace an app logo (multipart/form-data)."""
    researcher = get_current_researcher()
    conn = get_db()
    existing = conn.execute("SELECT app_id, logo_path FROM app WHERE app_id = ?", (app_id,)).fetchone()
    if existing is None:
        raise APIError("NOT_FOUND", "Application not found.", 404)

    file_storage = request.files.get("logo")
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    saved_name = validate_and_save_logo(file_storage, upload_dir)
    old_logo = existing["logo_path"]

    now = _now_iso()
    conn.execute(
        "UPDATE app SET logo_path = ?, updated_at = ? WHERE app_id = ?",
        (saved_name, now, app_id),
    )
    log_audit_event(conn, researcher["user_id"], "UPLOAD_LOGO", "app", app_id)
    conn.commit()

    if old_logo and old_logo != saved_name:
        remove_logo_file(old_logo, upload_dir)

    return jsonify(
        {
            "data": {
                "app_id": app_id,
                "logo_url": f"/api/v1/apps/{app_id}/logo",
                "has_logo": True,
            }
        }
    )


@bp.delete("/<int:app_id>/logo")
@login_required
def delete_app_logo(app_id: int):
    """API-017: Remove an app logo while preserving the app and historic responses."""
    researcher = get_current_researcher()
    conn = get_db()
    existing = conn.execute("SELECT app_id, logo_path FROM app WHERE app_id = ?", (app_id,)).fetchone()
    if existing is None:
        raise APIError("NOT_FOUND", "Application not found.", 404)

    old_logo = existing["logo_path"]
    now = _now_iso()
    conn.execute("UPDATE app SET logo_path = NULL, updated_at = ? WHERE app_id = ?", (now, app_id))
    log_audit_event(conn, researcher["user_id"], "DELETE_LOGO", "app", app_id)
    conn.commit()
    remove_logo_file(old_logo, current_app.config["UPLOAD_FOLDER"])

    return jsonify({"data": {"app_id": app_id, "logo_url": None, "has_logo": False}})
