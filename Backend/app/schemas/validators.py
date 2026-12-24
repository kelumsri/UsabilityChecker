"""Request parsing and validation helpers."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.extensions import APIError
from migrations.seed_questions import APP_CATEGORIES


def get_json_body() -> dict[str, Any]:
    from flask import request

    data = request.get_json(silent=True)
    if data is None or not isinstance(data, dict):
        raise APIError(
            code="INVALID_JSON",
            message="Request body must be a valid JSON object.",
            status_code=400,
        )
    return data


def parse_pagination(args: Any, default_per_page: int = 25, max_per_page: int = 100) -> tuple[int, int]:
    try:
        page = int(args.get("page", 1))
        per_page = int(args.get("per_page", default_per_page))
    except (TypeError, ValueError):
        raise APIError("VALIDATION_ERROR", "Pagination parameters must be integers.", 422)
    if page < 1:
        page = 1
    if per_page < 1:
        per_page = 1
    if per_page > max_per_page:
        per_page = max_per_page
    return page, per_page


def parse_iso_date(value: str | None, field_name: str, end_of_day: bool = False) -> str | None:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        if len(raw) == 10:
            dt = datetime.strptime(raw, "%Y-%m-%d")
            return dt.strftime("%Y-%m-%dT23:59:59Z" if end_of_day else "%Y-%m-%dT00:00:00Z")
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise APIError(
            "VALIDATION_ERROR",
            f"Invalid date format for '{field_name}'. Use YYYY-MM-DD or ISO 8601.",
            422,
            [{"field": field_name, "issue": "invalid_date"}],
        )


def parse_int_param(value: Any, field_name: str) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise APIError(
            "VALIDATION_ERROR",
            f"Parameter '{field_name}' must be an integer.",
            422,
            [{"field": field_name, "issue": "invalid_integer"}],
        )


def validate_app_payload(data: dict[str, Any]) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    name = str(data.get("name", "")).strip()
    category = str(data.get("category", "")).strip()
    description = data.get("description")
    if description is not None:
        description = str(description).strip()
        if len(description) > 1000:
            errors.append({"field": "description", "issue": "max_length_1000"})
        if description == "":
            description = None

    if not name:
        errors.append({"field": "name", "issue": "required"})
    elif len(name) > 120:
        errors.append({"field": "name", "issue": "max_length_120"})

    if not category:
        errors.append({"field": "category", "issue": "required"})
    elif category not in APP_CATEGORIES:
        errors.append(
            {
                "field": "category",
                "issue": "invalid_value",
                "allowed": APP_CATEGORIES,
            }
        )

    if errors:
        raise APIError("VALIDATION_ERROR", "Application details are invalid.", 422, errors)

    is_active = data.get("is_active", True)
    if not isinstance(is_active, bool):
        is_active = bool(int(is_active)) if str(is_active) in {"0", "1"} else True

    return {
        "name": name,
        "category": category,
        "description": description,
        "is_active": 1 if is_active else 0,
    }


def parse_filters(args: Any) -> dict[str, Any]:
    app_id = parse_int_param(args.get("app_id"), "app_id")
    date_from = parse_iso_date(args.get("date_from"), "date_from", end_of_day=False)
    date_to = parse_iso_date(args.get("date_to"), "date_to", end_of_day=True)
    version = args.get("questionnaire_version")
    if version is not None:
        version = str(version).strip() or None
    return {
        "app_id": app_id,
        "date_from": date_from,
        "date_to": date_to,
        "questionnaire_version": version,
    }


def build_response_where(
    filters: dict[str, Any], alias: str = "r"
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if filters.get("app_id") is not None:
        clauses.append(f"{alias}.app_id = ?")
        params.append(filters["app_id"])
    if filters.get("date_from"):
        clauses.append(f"{alias}.submitted_at >= ?")
        params.append(filters["date_from"])
    if filters.get("date_to"):
        clauses.append(f"{alias}.submitted_at <= ?")
        params.append(filters["date_to"])
    if filters.get("questionnaire_version"):
        clauses.append(f"{alias}.questionnaire_version = ?")
        params.append(filters["questionnaire_version"])
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params
