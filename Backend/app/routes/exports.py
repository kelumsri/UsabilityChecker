"""CSV export routes (API-034 through API-036)."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, Response, current_app, request

from app.db import get_db
from app.schemas.validators import parse_filters
from app.security import get_current_researcher, login_required
from app.services.audit import log_audit_event
from app.services.export_service import (
    export_analysis_csv,
    export_responses_csv,
    export_summary_csv,
)

bp = Blueprint("exports_api", __name__, url_prefix="/api/v1/admin/exports")


def _csv_response(csv_text: str, prefix: str) -> Response:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"usabilitycheck_{prefix}_{stamp}.csv"
    resp = Response(csv_text, status=200, mimetype="text/csv; charset=utf-8")
    resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.get("/responses.csv")
@login_required
def download_responses_csv():
    """API-034: Filtered anonymous response-level CSV export."""
    filters = parse_filters(request.args)
    conn = get_db()
    csv_text = export_responses_csv(conn, filters)
    researcher = get_current_researcher()
    log_audit_event(conn, researcher["user_id"], "EXPORT_RESPONSES_CSV", "export", None)
    conn.commit()
    return _csv_response(csv_text, "responses")


@bp.get("/summary.csv")
@login_required
def download_summary_csv():
    """API-035: Filtered aggregate score and descriptive summary CSV export."""
    filters = parse_filters(request.args)
    conn = get_db()
    csv_text = export_summary_csv(
        conn,
        filters,
        low_score_threshold=float(current_app.config["LOW_SCORE_THRESHOLD"]),
    )
    researcher = get_current_researcher()
    log_audit_event(conn, researcher["user_id"], "EXPORT_SUMMARY_CSV", "export", None)
    conn.commit()
    return _csv_response(csv_text, "summary")


@bp.get("/analysis.csv")
@login_required
def download_analysis_csv():
    """API-036: Statistical analysis output CSV export."""
    filters = parse_filters(request.args)
    conn = get_db()
    csv_text = export_analysis_csv(
        conn,
        filters,
        target_n=int(current_app.config["TARGET_SAMPLE_SIZE"]),
        contingency_n=int(current_app.config["MIN_CONTINGENCY_SAMPLE_SIZE"]),
    )
    researcher = get_current_researcher()
    log_audit_event(conn, researcher["user_id"], "EXPORT_ANALYSIS_CSV", "export", None)
    conn.commit()
    return _csv_response(csv_text, "analysis")
