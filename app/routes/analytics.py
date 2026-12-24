"""Dashboard analytics and statistical analysis endpoints (API-024 through API-033)."""

from __future__ import annotations

import json
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from app.db import get_db
from app.extensions import APIError
from app.schemas.validators import (
    build_response_where,
    get_json_body,
    parse_filters,
    parse_iso_date,
)
from app.security import get_current_researcher, login_required
from app.services.scoring import aggregate_scores
from app.services.statistics import (
    compute_correlations,
    compute_descriptive_statistics,
    compute_regressions,
    compute_reliability,
    compute_thematic_summary,
    load_analysis_dataframe,
)

bp = Blueprint("analytics_api", __name__, url_prefix="/api/v1/admin")


def _load_answers_by_response(conn: Any, filters: dict[str, Any]) -> list[dict[int, int]]:
    where_sql, params = build_response_where(filters, alias="r")
    rows = conn.execute(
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
    for row in rows:
        rid = int(row["response_id"])
        by_resp.setdefault(rid, {})
        if row["question_id"] is not None:
            by_resp[rid][int(row["question_id"])] = int(row["value"])
    return list(by_resp.values())


def _parse_json_filters(payload: dict[str, Any]) -> dict[str, Any]:
    raw_app_id = payload.get("app_id")
    app_id = None
    if raw_app_id is not None and str(raw_app_id).strip() != "":
        try:
            app_id = int(raw_app_id)
        except (TypeError, ValueError):
            raise APIError("VALIDATION_ERROR", "app_id must be an integer.", 422)
    return {
        "app_id": app_id,
        "date_from": parse_iso_date(payload.get("date_from"), "date_from", end_of_day=False),
        "date_to": parse_iso_date(payload.get("date_to"), "date_to", end_of_day=True),
        "questionnaire_version": str(payload.get("questionnaire_version")).strip()
        if payload.get("questionnaire_version")
        else None,
    }


def _store_analysis_run(
    conn: Any,
    analysis_type: str,
    filters: dict[str, Any],
    result: dict[str, Any],
) -> int:
    researcher = get_current_researcher()
    version = filters.get("questionnaire_version") or current_app.config["ACTIVE_QUESTIONNAIRE_VERSION"]
    cursor = conn.execute(
        """
        INSERT INTO analysis_run (
            analysis_type, filters_json, result_json,
            questionnaire_version, generated_by, method_version
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            analysis_type,
            json.dumps(filters),
            json.dumps(result),
            version,
            researcher["user_id"] if researcher else None,
            current_app.config["METHOD_VERSION"],
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


@bp.get("/analytics/overview")
@login_required
def analytics_overview():
    """API-024: Dashboard KPIs, overall scores, dimension means, and per-app counts."""
    filters = parse_filters(request.args)
    threshold = float(request.args.get("threshold", current_app.config["LOW_SCORE_THRESHOLD"]))
    target_n = int(current_app.config["TARGET_SAMPLE_SIZE"])
    contingency_n = int(current_app.config["MIN_CONTINGENCY_SAMPLE_SIZE"])

    conn = get_db()
    responses_answers = _load_answers_by_response(conn, filters)
    summary = aggregate_scores(responses_answers, low_score_threshold=threshold)

    app_counts_where, app_counts_params = build_response_where(
        {k: v for k, v in filters.items() if k != "app_id"}, alias="r"
    )
    app_rows = conn.execute(
        f"""
        SELECT a.app_id, a.name, a.category, a.is_active,
               COUNT(r.response_id) AS response_count
        FROM app a
        LEFT JOIN response r ON r.app_id = a.app_id
        {app_counts_where.replace('WHERE ', 'AND ') if app_counts_where else ''}
        GROUP BY a.app_id
        ORDER BY response_count DESC, a.name COLLATE NOCASE ASC
        """,
        app_counts_params,
    ).fetchall()

    total_apps = int(conn.execute("SELECT COUNT(*) AS cnt FROM app").fetchone()["cnt"])
    active_apps = int(conn.execute("SELECT COUNT(*) AS cnt FROM app WHERE is_active = 1").fetchone()["cnt"])

    # Compute rating distribution for Section B-D (1..5 counts)
    where_sql, params = build_response_where(filters, alias="r")
    dist_rows = conn.execute(
        f"""
        SELECT a.value, COUNT(*) AS cnt
        FROM answer a
        JOIN response r ON r.response_id = a.response_id
        {where_sql}
        GROUP BY a.value
        ORDER BY a.value ASC
        """,
        params,
    ).fetchall()
    rating_dist = {str(v): 0 for v in range(1, 6)}
    for dr in dist_rows:
        rating_dist[str(dr["value"])] = int(dr["cnt"])

    n = summary["response_count"]
    sample_warning = None
    if n < contingency_n:
        sample_warning = (
            f"Current sample size (n={n}) is below the contingency minimum ({contingency_n}) "
            f"and target ({target_n}). Interpret results carefully."
        )
    elif n < target_n:
        sample_warning = f"Current sample size (n={n}) is below the planned target ({target_n})."

    return jsonify(
        {
            "data": {
                "total_responses": n,
                "total_apps": total_apps,
                "active_apps": active_apps,
                "target_sample_size": target_n,
                "contingency_sample_size": contingency_n,
                "sample_size_warning": sample_warning,
                "threshold": threshold,
                "scores": {
                    "overall_usability": summary["overall_usability"],
                    "satisfaction": summary["satisfaction"],
                    "continued_usage_intention": summary["continued_usage_intention"],
                    "dimensions": summary["dimensions"],
                },
                "low_dimensions": summary["low_dimensions"],
                "rating_distribution": rating_dist,
                "apps": [dict(r) for r in app_rows],
            }
        }
    )


@bp.get("/analytics/apps/<int:app_id>")
@login_required
def analytics_for_app(app_id: int):
    """API-025: Dimension means, construct means, distributions, and n for one app."""
    conn = get_db()
    app_row = conn.execute(
        "SELECT app_id, name, category, description, is_active FROM app WHERE app_id = ?",
        (app_id,),
    ).fetchone()
    if app_row is None:
        raise APIError("NOT_FOUND", "Application not found.", 404)

    filters = parse_filters(request.args)
    filters["app_id"] = app_id
    threshold = float(request.args.get("threshold", current_app.config["LOW_SCORE_THRESHOLD"]))
    responses_answers = _load_answers_by_response(conn, filters)
    summary = aggregate_scores(responses_answers, low_score_threshold=threshold)

    # Dimension-level frequency distributions (1..5 counts per Q6-Q12)
    where_sql, params = build_response_where(filters, alias="r")
    dist_rows = conn.execute(
        f"""
        SELECT a.question_id, a.value, COUNT(*) AS cnt
        FROM answer a
        JOIN response r ON r.response_id = a.response_id
        {where_sql}
        GROUP BY a.question_id, a.value
        ORDER BY a.question_id ASC, a.value ASC
        """,
        params,
    ).fetchall()
    distributions: dict[str, dict[str, int]] = {}
    for dr in dist_rows:
        qkey = f"q{dr['question_id']}"
        distributions.setdefault(qkey, {str(v): 0 for v in range(1, 6)})[str(dr["value"])] = int(dr["cnt"])

    return jsonify(
        {
            "data": {
                "app": {
                    "app_id": app_row["app_id"],
                    "name": app_row["name"],
                    "category": app_row["category"],
                    "description": app_row["description"],
                    "is_active": bool(app_row["is_active"]),
                },
                **summary,
                "question_distributions": distributions,
            }
        }
    )


@bp.get("/analytics/compare")
@login_required
def analytics_compare():
    """API-026: Compare selected apps; enforce compatible questionnaire versions (BR-07, FR-021)."""
    raw_ids = request.args.get("app_ids", "").strip()
    if not raw_ids:
        raise APIError(
            "VALIDATION_ERROR",
            "Provide at least one app_id via 'app_ids' (comma-separated).",
            422,
            [{"field": "app_ids", "issue": "required"}],
        )

    try:
        app_ids = [int(x.strip()) for x in raw_ids.split(",") if x.strip()]
    except ValueError:
        raise APIError("VALIDATION_ERROR", "'app_ids' must be comma-separated integers.", 422)

    if len(app_ids) < 2:
        raise APIError("VALIDATION_ERROR", "Select at least two applications to compare.", 422)

    filters_base = parse_filters(request.args)
    threshold = float(request.args.get("threshold", current_app.config["LOW_SCORE_THRESHOLD"]))
    conn = get_db()

    # Verify all apps exist and check questionnaire versions present in filtered responses.
    versions_found: set[str] = set()
    app_versions: dict[int, list[str]] = {}
    apps_meta = {}

    for aid in app_ids:
        row = conn.execute("SELECT app_id, name, category, is_active FROM app WHERE app_id = ?", (aid,)).fetchone()
        if row is None:
            raise APIError("NOT_FOUND", f"Application with app_id={aid} not found.", 404)
        apps_meta[aid] = dict(row)

        f = {**filters_base, "app_id": aid}
        w_sql, w_params = build_response_where(f, alias="r")
        v_rows = conn.execute(
            f"SELECT DISTINCT r.questionnaire_version FROM response r {w_sql}",
            w_params,
        ).fetchall()
        v_list = sorted(str(vr["questionnaire_version"]) for vr in v_rows)
        app_versions[aid] = v_list
        versions_found.update(v_list)

    if len(versions_found) > 1:
        raise APIError(
            "VERSION_MISMATCH",
            "Selected applications contain responses from different questionnaire versions and cannot be compared directly.",
            409,
            [{"app_versions": app_versions, "versions_found": sorted(versions_found)}],
        )

    comparison = []
    for aid in app_ids:
        f = {**filters_base, "app_id": aid}
        agg = aggregate_scores(_load_answers_by_response(conn, f), low_score_threshold=threshold)
        comparison.append(
            {
                "app_id": aid,
                "name": apps_meta[aid]["name"],
                "category": apps_meta[aid]["category"],
                "is_active": bool(apps_meta[aid]["is_active"]),
                "questionnaire_versions": app_versions[aid],
                "response_count": agg["response_count"],
                "small_sample_warning": agg["response_count"] < 30,
                "overall_usability": agg["overall_usability"],
                "satisfaction": agg["satisfaction"],
                "continued_usage_intention": agg["continued_usage_intention"],
                "dimensions": agg["dimensions"],
                "low_dimensions": agg["low_dimensions"],
            }
        )

    return jsonify(
        {
            "data": {
                "questionnaire_version": next(iter(versions_found), None),
                "threshold": threshold,
                "apps": comparison,
                "caveat": (
                    "Comparisons require identical questionnaire versions. "
                    "Always review sample size (n) before interpreting differences between apps."
                ),
            }
        }
    )


@bp.get("/analytics/low-dimensions")
@login_required
def analytics_low_dimensions():
    """API-027: Return usability dimensions below configured threshold with n and mean score."""
    filters = parse_filters(request.args)
    try:
        threshold = float(request.args.get("threshold", current_app.config["LOW_SCORE_THRESHOLD"]))
    except (TypeError, ValueError):
        raise APIError("VALIDATION_ERROR", "threshold must be a number.", 422)

    conn = get_db()
    agg = aggregate_scores(_load_answers_by_response(conn, filters), low_score_threshold=threshold)
    return jsonify(
        {
            "data": {
                "threshold": threshold,
                "response_count": agg["response_count"],
                "low_dimensions": agg["low_dimensions"],
                "note": (
                    "Flagged dimensions indicate areas where respondents gave lower ratings. "
                    "They are indicators for investigation, not proof of causal design defects."
                ),
            }
        }
    )


@bp.post("/analysis/descriptive")
@login_required
def analysis_descriptive():
    """API-028: Run descriptive statistics for selected filters."""
    payload = request.get_json(silent=True) or {}
    filters = _parse_json_filters(payload)
    conn = get_db()
    df = load_analysis_dataframe(conn, filters)
    result = compute_descriptive_statistics(
        df,
        app_id=filters.get("app_id"),
        target_n=int(current_app.config["TARGET_SAMPLE_SIZE"]),
        contingency_n=int(current_app.config["MIN_CONTINGENCY_SAMPLE_SIZE"]),
    )
    run_id = _store_analysis_run(conn, "descriptive", filters, result)
    return jsonify({"data": {**result, "analysis_id": run_id}})


@bp.post("/analysis/reliability")
@login_required
def analysis_reliability():
    """API-029: Run Cronbach's alpha for multi-item constructs (Q13-Q16, Q17-Q19)."""
    payload = request.get_json(silent=True) or {}
    filters = _parse_json_filters(payload)
    conn = get_db()
    df = load_analysis_dataframe(conn, filters)
    result = compute_reliability(
        df,
        target_n=int(current_app.config["TARGET_SAMPLE_SIZE"]),
        contingency_n=int(current_app.config["MIN_CONTINGENCY_SAMPLE_SIZE"]),
    )
    run_id = _store_analysis_run(conn, "reliability", filters, result)
    return jsonify({"data": {**result, "analysis_id": run_id}})


@bp.post("/analysis/correlation")
@login_required
def analysis_correlation():
    """API-030: Run Pearson (or optional Spearman) correlations and matrix."""
    payload = request.get_json(silent=True) or {}
    filters = _parse_json_filters(payload)
    method = str(payload.get("method", "pearson")).lower()
    if method not in {"pearson", "spearman"}:
        raise APIError("VALIDATION_ERROR", "method must be 'pearson' or 'spearman'.", 422)

    conn = get_db()
    df = load_analysis_dataframe(conn, filters)
    result = compute_correlations(
        df,
        method=method,
        target_n=int(current_app.config["TARGET_SAMPLE_SIZE"]),
        contingency_n=int(current_app.config["MIN_CONTINGENCY_SAMPLE_SIZE"]),
    )
    run_id = _store_analysis_run(conn, f"correlation_{method}", filters, result)
    return jsonify({"data": {**result, "analysis_id": run_id}})


@bp.post("/analysis/regression")
@login_required
def analysis_regression():
    """API-031: Run approved OLS regression models (Model 1 H1, Model 2 RQ4, Model 3 H2)."""
    payload = request.get_json(silent=True) or {}
    filters = _parse_json_filters(payload)
    models = payload.get("models")
    if models is not None and not isinstance(models, list):
        raise APIError("VALIDATION_ERROR", "'models' must be a list of model IDs.", 422)

    conn = get_db()
    df = load_analysis_dataframe(conn, filters)
    result = compute_regressions(
        df,
        selected_models=models,
        target_n=int(current_app.config["TARGET_SAMPLE_SIZE"]),
        contingency_n=int(current_app.config["MIN_CONTINGENCY_SAMPLE_SIZE"]),
    )
    run_id = _store_analysis_run(conn, "regression", filters, result)
    return jsonify({"data": {**result, "analysis_id": run_id}})


@bp.get("/analysis/runs/<int:analysis_id>")
@login_required
def get_analysis_run(analysis_id: int):
    """API-032: Retrieve a stored analysis run record."""
    conn = get_db()
    row = conn.execute(
        """
        SELECT analysis_id, analysis_type, filters_json, result_json,
               questionnaire_version, generated_at, generated_by, method_version
        FROM analysis_run
        WHERE analysis_id = ?
        """,
        (analysis_id,),
    ).fetchone()
    if row is None:
        raise APIError("NOT_FOUND", "Analysis run not found.", 404)
    return jsonify(
        {
            "data": {
                "analysis_id": row["analysis_id"],
                "analysis_type": row["analysis_type"],
                "filters": json.loads(row["filters_json"]),
                "result": json.loads(row["result_json"]),
                "questionnaire_version": row["questionnaire_version"],
                "generated_at": row["generated_at"],
                "generated_by": row["generated_by"],
                "method_version": row["method_version"],
            }
        }
    )


@bp.get("/analysis/feedback-themes")
@login_required
def analysis_feedback_themes():
    """API-033: Return theme frequency counts and coded feedback shares."""
    filters = parse_filters(request.args)
    conn = get_db()
    result = compute_thematic_summary(conn, filters)
    return jsonify({"data": result})
