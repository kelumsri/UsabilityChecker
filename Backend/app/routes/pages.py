"""Server-rendered HTML page routes for public survey and researcher portal."""

from __future__ import annotations

from flask import Blueprint, current_app, redirect, render_template, url_for

from app.security import ensure_csrf_token, get_current_researcher

bp = Blueprint("pages", __name__)


@bp.get("/")
def home():
    return render_template("public/home.html")


@bp.get("/evaluate")
def evaluate():
    return render_template(
        "public/survey.html",
        allow_free_text_app=bool(current_app.config["ALLOW_FREE_TEXT_APP"]),
        q20_q21_required=bool(current_app.config["Q20_Q21_REQUIRED"]),
    )


@bp.get("/thank-you")
def thank_you():
    return render_template("public/thank_you.html")


@bp.get("/researcher/login")
def researcher_login():
    if get_current_researcher() is not None:
        return redirect(url_for("pages.researcher_dashboard"))
    return render_template("admin/login.html")


@bp.get("/researcher")
@bp.get("/researcher/dashboard")
def researcher_dashboard():
    researcher = get_current_researcher()
    if researcher is None:
        return redirect(url_for("pages.researcher_login"))
    return render_template(
        "admin/dashboard.html",
        researcher=researcher,
        csrf_token=ensure_csrf_token(),
        low_score_threshold=current_app.config["LOW_SCORE_THRESHOLD"],
        target_sample_size=current_app.config["TARGET_SAMPLE_SIZE"],
    )


@bp.get("/researcher/apps")
def researcher_apps():
    researcher = get_current_researcher()
    if researcher is None:
        return redirect(url_for("pages.researcher_login"))
    return render_template(
        "admin/apps.html",
        researcher=researcher,
        csrf_token=ensure_csrf_token(),
    )


@bp.get("/researcher/responses")
def researcher_responses():
    researcher = get_current_researcher()
    if researcher is None:
        return redirect(url_for("pages.researcher_login"))
    return render_template(
        "admin/responses.html",
        researcher=researcher,
        csrf_token=ensure_csrf_token(),
    )


@bp.get("/researcher/analysis")
def researcher_analysis():
    researcher = get_current_researcher()
    if researcher is None:
        return redirect(url_for("pages.researcher_login"))
    return render_template(
        "admin/analysis.html",
        researcher=researcher,
        csrf_token=ensure_csrf_token(),
    )
