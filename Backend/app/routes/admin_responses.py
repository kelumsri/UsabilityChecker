"""Researcher response, feedback, and question endpoints (API-018 through API-023)."""

from __future__ import annotations

import json
import math

from flask import Blueprint, current_app, jsonify, request

from app.db import get_db
from app.extensions import APIError
from app.schemas.validators import (
    build_response_where,
    get_json_body,
    parse_filters,
    parse_int_param,
    parse_pagination,
)
from app.security import get_current_researcher, login_required
from app.services.audit import log_audit_event
from app.services.scoring import aggregate_scores, score_single_response

bp = Blueprint("admin_responses_api", __name__, url_prefix="/api/v1/admin")


@bp.get("/responses")
@login_required
def list_responses():
    """API-018: Paginated anonymous response list with optional filters (no PII)."""
    page, per_page = parse_pagination(request.args)
    filters = parse_filters(request.args)
    where_sql, params = build_response_where(filters, alias="r")

    conn = get_db()
    total = int(
        conn.execute(f"SELECT COUNT(*) AS cnt FROM response r {where_sql}", params).fetchone()["cnt"]
    )
    offset = (page - 1) * per_page

    rows = conn.execute(
        f"""
        SELECT r.response_id, r.app_id, a.name AS app_name, r.questionnaire_version,
               r.age_group, r.app_category, r.app_name_other, r.usage_duration,
               r.usage_frequency, r.submitted_at
        FROM response r
        JOIN app a ON a.app_id = r.app_id
        {where_sql}
        ORDER BY r.submitted_at DESC, r.response_id DESC
        LIMIT ? OFFSET ?
        """,
        (*params, per_page, offset),
    ).fetchall()

    ans_by_resp: dict[int, dict[int, int]] = {}
    if rows:
        ids = [int(r["response_id"]) for r in rows]
        placeholders = ",".join("?" for _ in ids)
        for ar in conn.execute(
            f"SELECT response_id, question_id, value FROM answer WHERE response_id IN ({placeholders})",
            ids,
        ).fetchall():
            ans_by_resp.setdefault(int(ar["response_id"]), {})[int(ar["question_id"])] = int(ar["value"])

    items = []
    for r in rows:
        rid = int(r["response_id"])
        scores = score_single_response(ans_by_resp.get(rid, {}))
        items.append(
            {
                "response_id": rid,
                "app_id": r["app_id"],
                "app_name": r["app_name"],
                "questionnaire_version": r["questionnaire_version"],
                "age_group": r["age_group"],
                "app_category": r["app_category"],
                "app_name_other": r["app_name_other"],
                "usage_duration": r["usage_duration"],
                "usage_frequency": r["usage_frequency"],
                "submitted_at": r["submitted_at"],
                "scores": {
                    "overall_usability": scores["overall_usability"],
                    "satisfaction": scores["satisfaction"],
                    "continued_usage_intention": scores["continued_intention"],
                },
            }
        )

    return jsonify(
        {
            "data": items,
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "pages": max(1, math.ceil(total / per_page)) if total > 0 else 1,
            },
        }
    )


@bp.get("/responses/<int:response_id>")
@login_required
def get_response_detail(response_id: int):
    """API-019: Retrieve one anonymous response with all Likert answers, scores, and feedback."""
    conn = get_db()
    r = conn.execute(
        """
        SELECT r.response_id, r.app_id, a.name AS app_name, r.questionnaire_version,
               r.age_group, r.app_category, r.app_name_other, r.usage_duration,
               r.usage_frequency, r.consent_given, r.submitted_at
        FROM response r
        JOIN app a ON a.app_id = r.app_id
        WHERE r.response_id = ?
        """,
        (response_id,),
    ).fetchone()
    if r is None:
        raise APIError("NOT_FOUND", "Response not found.", 404)

    ans_rows = conn.execute(
        """
        SELECT a.question_id, q.section, q.dimension, q.text, a.value
        FROM answer a
        JOIN question q ON q.question_id = a.question_id
        WHERE a.response_id = ?
        ORDER BY q.display_order ASC
        """,
        (response_id,),
    ).fetchall()

    fb_rows = conn.execute(
        """
        SELECT f.feedback_id, f.question_id, q.text AS question_text, f.text, f.theme, f.created_at
        FROM feedback f
        JOIN question q ON q.question_id = f.question_id
        WHERE f.response_id = ?
        ORDER BY q.display_order ASC
        """,
        (response_id,),
    ).fetchall()

    amap = {int(a["question_id"]): int(a["value"]) for a in ans_rows}
    scores = score_single_response(amap)

    return jsonify(
        {
            "data": {
                "response_id": r["response_id"],
                "app_id": r["app_id"],
                "app_name": r["app_name"],
                "questionnaire_version": r["questionnaire_version"],
                "age_group": r["age_group"],
                "app_category": r["app_category"],
                "app_name_other": r["app_name_other"],
                "usage_duration": r["usage_duration"],
                "usage_frequency": r["usage_frequency"],
                "consent_given": bool(r["consent_given"]),
                "submitted_at": r["submitted_at"],
                "scores": scores,
                "answers": [dict(a) for a in ans_rows],
                "feedback": [dict(f) for f in fb_rows],
            }
        }
    )


@bp.get("/apps/<int:app_id>/responses/summary")
@login_required
def get_app_responses_summary(app_id: int):
    """API-020: Response counts and score summaries for one app."""
    conn = get_db()
    app_row = conn.execute(
        "SELECT app_id, name, category, is_active FROM app WHERE app_id = ?", (app_id,)
    ).fetchone()
    if app_row is None:
        raise APIError("NOT_FOUND", "Application not found.", 404)

    filters = parse_filters(request.args)
    filters["app_id"] = app_id
    where_sql, params = build_response_where(filters, alias="r")

    ans_rows = conn.execute(
        f"""
        SELECT r.response_id, a.question_id, a.value
        FROM response r
        LEFT JOIN answer a ON a.response_id = r.response_id
        {where_sql}
        ORDER BY r.response_id ASC
        """,
        params,
    ).fetchall()

    by_resp: dict[int, dict[int, int]] = {}
    for ar in ans_rows:
        rid = int(ar["response_id"])
        by_resp.setdefault(rid, {})
        if ar["question_id"] is not None:
            by_resp[rid][int(ar["question_id"])] = int(ar["value"])

    threshold = float(current_app.config["LOW_SCORE_THRESHOLD"])
    summary = aggregate_scores(list(by_resp.values()), low_score_threshold=threshold)
    return jsonify(
        {
            "data": {
                "app_id": app_row["app_id"],
                "app_name": app_row["name"],
                "category": app_row["category"],
                "is_active": bool(app_row["is_active"]),
                **summary,
            }
        }
    )


@bp.get("/feedback")
@login_required
def list_feedback():
    """API-021: List open-ended feedback filterable by app, question, date, and theme."""
    page, per_page = parse_pagination(request.args)
    filters = parse_filters(request.args)
    question_id = parse_int_param(request.args.get("question_id"), "question_id")
    theme = request.args.get("theme")

    where_sql, params = build_response_where(filters, alias="r")
    extra_clauses: list[str] = []
    if question_id is not None:
        extra_clauses.append("f.question_id = ?")
        params.append(question_id)
    if theme is not None and theme.strip():
        if theme.strip().lower() == "uncoded":
            extra_clauses.append("(f.theme IS NULL OR TRIM(f.theme) = '')")
        else:
            extra_clauses.append("f.theme = ?")
            params.append(theme.strip())

    if extra_clauses:
        where_sql = (where_sql + " AND " if where_sql else "WHERE ") + " AND ".join(extra_clauses)

    conn = get_db()
    total = int(
        conn.execute(
            f"""
            SELECT COUNT(*) AS cnt
            FROM feedback f
            JOIN response r ON r.response_id = f.response_id
            {where_sql}
            """,
            params,
        ).fetchone()["cnt"]
    )
    offset = (page - 1) * per_page

    rows = conn.execute(
        f"""
        SELECT f.feedback_id, f.response_id, f.question_id, q.text AS question_text,
               f.text, f.theme, f.created_at, r.app_id, a.name AS app_name, r.submitted_at
        FROM feedback f
        JOIN response r ON r.response_id = f.response_id
        JOIN app a ON a.app_id = r.app_id
        JOIN question q ON q.question_id = f.question_id
        {where_sql}
        ORDER BY r.submitted_at DESC, f.feedback_id DESC
        LIMIT ? OFFSET ?
        """,
        (*params, per_page, offset),
    ).fetchall()

    return jsonify(
        {
            "data": [dict(r) for r in rows],
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "pages": max(1, math.ceil(total / per_page)) if total > 0 else 1,
            },
        }
    )


@bp.patch("/feedback/<int:feedback_id>/theme")
@login_required
def update_feedback_theme(feedback_id: int):
    """API-022: Assign or update researcher theme tag on an open-ended feedback item."""
    payload = get_json_body()
    raw_theme = payload.get("theme")
    theme: str | None = None
    if raw_theme is not None:
        theme = str(raw_theme).strip()
        if len(theme) > 120:
            raise APIError(
                "VALIDATION_ERROR",
                "Theme must be 120 characters or fewer.",
                422,
                [{"field": "theme", "issue": "max_length_120"}],
            )
        if theme == "":
            theme = None

    researcher = get_current_researcher()
    conn = get_db()
    existing = conn.execute(
        "SELECT feedback_id FROM feedback WHERE feedback_id = ?", (feedback_id,)
    ).fetchone()
    if existing is None:
        raise APIError("NOT_FOUND", "Feedback record not found.", 404)

    conn.execute("UPDATE feedback SET theme = ? WHERE feedback_id = ?", (theme, feedback_id))
    log_audit_event(
        conn,
        researcher["user_id"],
        "TAG_FEEDBACK",
        "feedback",
        feedback_id,
        f"theme={theme or 'cleared'}",
    )
    conn.commit()
    return jsonify({"data": {"feedback_id": feedback_id, "theme": theme}})


@bp.get("/questions")
@login_required
def list_admin_questions():
    """API-023: List all question definitions and versions for researcher review."""
    version = request.args.get("questionnaire_version")
    conn = get_db()
    if version and version.strip():
        rows = conn.execute(
            """
            SELECT * FROM question
            WHERE questionnaire_version = ?
            ORDER BY display_order ASC
            """,
            (version.strip(),),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM question ORDER BY questionnaire_version DESC, display_order ASC"
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        item["options"] = json.loads(item.pop("options_json")) if item.get("options_json") else None
        item["is_required"] = bool(item["is_required"])
        item["is_active"] = bool(item["is_active"])
        items.append(item)
    return jsonify({"data": items})
