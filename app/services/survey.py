"""Survey loading, validation, and atomic transactional submission (SRS §7, §8, §11.8)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.extensions import APIError
from migrations.seed_questions import (
    AGE_GROUPS,
    APP_CATEGORIES,
    LIKERT_LABELS,
    USAGE_DURATIONS,
    USAGE_FREQUENCIES,
)


def load_active_questionnaire(
    conn: sqlite3.Connection,
    version: str,
) -> dict[str, Any]:
    """Return the active questionnaire version grouped by sections with Likert labels."""
    rows = conn.execute(
        """
        SELECT question_id, questionnaire_version, question_number, section,
               dimension, text, question_type, options_json, is_required,
               display_order, is_active
        FROM question
        WHERE questionnaire_version = ? AND is_active = 1
        ORDER BY display_order ASC
        """,
        (version,),
    ).fetchall()

    section_titles = {
        "A": "Background and App Usage",
        "B": "Ease of Use and Navigation (Perceived Usability)",
        "C": "User Satisfaction",
        "D": "Continued Usage Intention",
        "E": "Open-Ended Feedback",
    }

    sections_map: dict[str, list[dict[str, Any]]] = {k: [] for k in section_titles}
    flat_questions: list[dict[str, Any]] = []

    for r in rows:
        options = json.loads(r["options_json"]) if r["options_json"] else None
        q = {
            "question_id": r["question_id"],
            "questionnaire_version": r["questionnaire_version"],
            "question_number": r["question_number"],
            "section": r["section"],
            "dimension": r["dimension"],
            "text": r["text"],
            "question_type": r["question_type"],
            "options": options,
            "is_required": bool(r["is_required"]),
            "display_order": r["display_order"],
        }
        sections_map[r["section"]].append(q)
        flat_questions.append(q)

    sections = [
        {"section": code, "title": title, "questions": sections_map[code]}
        for code, title in section_titles.items()
    ]

    return {
        "questionnaire_version": version,
        "total_items": len(flat_questions),
        "likert_scale": [
            {"value": value, "label": label} for value, label in LIKERT_LABELS.items()
        ],
        "sections": sections,
        "questions": flat_questions,
    }


def _validate_choice(
    value: Any,
    field: str,
    allowed: list[str],
    errors: list[dict[str, Any]],
) -> str | None:
    if value is None or not str(value).strip():
        errors.append({"field": field, "issue": "required"})
        return None
    cleaned = str(value).strip()
    if cleaned not in allowed:
        errors.append({"field": field, "issue": "invalid_value", "allowed": allowed})
        return None
    return cleaned


def submit_evaluation(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    active_version: str,
    allow_free_text_app: bool = True,
) -> dict[str, Any]:
    """Validate and atomically insert a response, its Likert answers, and open feedback."""
    errors: list[dict[str, Any]] = []

    # Idempotency check (FR-011): return existing submission cleanly on duplicate retry.
    idem_key_raw = payload.get("idempotency_key")
    idempotency_key: str | None = None
    if idem_key_raw is not None and str(idem_key_raw).strip():
        idempotency_key = str(idem_key_raw).strip()
        if len(idempotency_key) > 128:
            errors.append({"field": "idempotency_key", "issue": "max_length_128"})
        else:
            existing = conn.execute(
                "SELECT response_id FROM response WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                return {
                    "response_id": existing["response_id"],
                    "submitted": True,
                    "duplicate_prevented": True,
                    "message": "Thank you. Your evaluation has already been submitted.",
                }

    # Consent & 18+ eligibility (BR-01, FR-002, FR-003).
    consent_given = payload.get("consent_given")
    if consent_given is not True:
        errors.append({"field": "consent_given", "issue": "consent_and_18_plus_required"})

    # Questionnaire version check.
    q_version = str(payload.get("questionnaire_version") or active_version).strip()
    if q_version != active_version:
        errors.append(
            {
                "field": "questionnaire_version",
                "issue": "version_mismatch",
                "expected": active_version,
            }
        )

    # Validate selected app exists and is active (BR-03, BR-06).
    app_id_raw = payload.get("app_id")
    app_id: int | None = None
    app_row = None
    try:
        app_id = int(app_id_raw)
    except (TypeError, ValueError):
        errors.append({"field": "app_id", "issue": "required_integer"})

    if app_id is not None:
        app_row = conn.execute(
            "SELECT app_id, name, category, is_active FROM app WHERE app_id = ?",
            (app_id,),
        ).fetchone()
        if app_row is None:
            errors.append({"field": "app_id", "issue": "app_not_found"})
        elif not app_row["is_active"]:
            errors.append({"field": "app_id", "issue": "app_inactive"})

    # Section A background choices.
    age_group = _validate_choice(payload.get("age_group"), "age_group", AGE_GROUPS, errors)
    raw_category = payload.get("app_category")
    if (raw_category is None or not str(raw_category).strip()) and app_row is not None:
        raw_category = app_row["category"]
    app_category = _validate_choice(raw_category, "app_category", APP_CATEGORIES, errors)
    usage_duration = _validate_choice(
        payload.get("usage_duration"), "usage_duration", USAGE_DURATIONS, errors
    )
    usage_frequency = _validate_choice(
        payload.get("usage_frequency"), "usage_frequency", USAGE_FREQUENCIES, errors
    )

    app_name_other = payload.get("app_name_other")
    if app_name_other is not None:
        app_name_other = str(app_name_other).strip()
        if app_name_other == "":
            app_name_other = None
        elif not allow_free_text_app:
            errors.append({"field": "app_name_other", "issue": "not_allowed"})
        elif len(app_name_other) > 120:
            errors.append({"field": "app_name_other", "issue": "max_length_120"})

    # Load active questions for validation.
    q_rows = conn.execute(
        """
        SELECT question_id, question_number, section, question_type, is_required
        FROM question
        WHERE questionnaire_version = ? AND is_active = 1
        ORDER BY display_order ASC
        """,
        (active_version,),
    ).fetchall()
    questions_by_id = {int(r["question_id"]): r for r in q_rows}
    likert_qids = {int(r["question_id"]) for r in q_rows if r["question_type"] == "likert"}
    open_qids = {int(r["question_id"]) for r in q_rows if r["question_type"] == "open"}

    # Validate Likert answers (Q6-Q19).
    answers_in = payload.get("answers")
    validated_answers: dict[int, int] = {}
    if not isinstance(answers_in, list):
        errors.append({"field": "answers", "issue": "must_be_list"})
    else:
        for idx, item in enumerate(answers_in):
            if not isinstance(item, dict):
                errors.append({"field": "answers", "index": idx, "issue": "invalid_item"})
                continue
            try:
                qid = int(item.get("question_id"))
            except (TypeError, ValueError):
                errors.append({"field": "answers", "index": idx, "issue": "invalid_question_id"})
                continue
            if qid not in questions_by_id:
                errors.append({"field": "answers", "question_id": qid, "issue": "unknown_question"})
                continue
            if qid not in likert_qids:
                errors.append({"field": "answers", "question_id": qid, "issue": "question_type_mismatch"})
                continue
            if qid in validated_answers:
                errors.append({"field": "answers", "question_id": qid, "issue": "duplicate_answer"})
                continue
            raw_val = item.get("value")
            if isinstance(raw_val, bool) or not isinstance(raw_val, int):
                try:
                    if isinstance(raw_val, bool) or (isinstance(raw_val, float) and not raw_val.is_integer()):
                        raise ValueError()
                    val = int(raw_val)
                except (TypeError, ValueError):
                    errors.append({"field": "answers", "question_id": qid, "issue": "must_be_integer_1_to_5"})
                    continue
            else:
                val = raw_val
            if val < 1 or val > 5:
                errors.append({"field": "answers", "question_id": qid, "issue": "out_of_range_1_to_5"})
                continue
            validated_answers[qid] = val

    # Check required Likert items are all present.
    for qid in sorted(likert_qids):
        if questions_by_id[qid]["is_required"] and qid not in validated_answers:
            errors.append({"field": "answers", "question_id": qid, "issue": "required"})

    # Validate open-ended feedback (Q20-Q22).
    feedback_in = payload.get("feedback", [])
    validated_feedback: dict[int, str] = {}
    if feedback_in is None:
        feedback_in = []
    if not isinstance(feedback_in, list):
        errors.append({"field": "feedback", "issue": "must_be_list"})
    else:
        for idx, item in enumerate(feedback_in):
            if not isinstance(item, dict):
                errors.append({"field": "feedback", "index": idx, "issue": "invalid_item"})
                continue
            try:
                qid = int(item.get("question_id"))
            except (TypeError, ValueError):
                errors.append({"field": "feedback", "index": idx, "issue": "invalid_question_id"})
                continue
            if qid not in questions_by_id:
                errors.append({"field": "feedback", "question_id": qid, "issue": "unknown_question"})
                continue
            if qid not in open_qids:
                errors.append({"field": "feedback", "question_id": qid, "issue": "question_type_mismatch"})
                continue
            if qid in validated_feedback:
                errors.append({"field": "feedback", "question_id": qid, "issue": "duplicate_feedback"})
                continue
            text_val = str(item.get("text", "")).strip()
            if len(text_val) > 2000:
                errors.append({"field": "feedback", "question_id": qid, "issue": "max_length_2000"})
                continue
            if text_val:
                validated_feedback[qid] = text_val

    for qid in sorted(open_qids):
        if questions_by_id[qid]["is_required"] and qid not in validated_feedback:
            errors.append({"field": "feedback", "question_id": qid, "issue": "required"})

    if errors:
        raise APIError(
            code="VALIDATION_ERROR",
            message="The submitted evaluation is incomplete or invalid.",
            status_code=422,
            details=errors,
        )

    # Atomic single transaction write (FR-010, BR-10).
    try:
        conn.execute("BEGIN IMMEDIATE;")
        cursor = conn.execute(
            """
            INSERT INTO response (
                app_id, questionnaire_version, age_group, app_category,
                app_name_other, usage_duration, usage_frequency,
                consent_given, idempotency_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                app_id,
                active_version,
                age_group,
                app_category,
                app_name_other,
                usage_duration,
                usage_frequency,
                idempotency_key,
            ),
        )
        response_id = int(cursor.lastrowid)

        for qid, val in validated_answers.items():
            conn.execute(
                "INSERT INTO answer (response_id, question_id, value) VALUES (?, ?, ?)",
                (response_id, qid, val),
            )

        for qid, text_val in validated_feedback.items():
            conn.execute(
                "INSERT INTO feedback (response_id, question_id, text) VALUES (?, ?, ?)",
                (response_id, qid, text_val),
            )

        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        if idempotency_key:
            existing = conn.execute(
                "SELECT response_id FROM response WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                return {
                    "response_id": existing["response_id"],
                    "submitted": True,
                    "duplicate_prevented": True,
                    "message": "Thank you. Your evaluation has already been submitted.",
                }
        raise APIError(
            code="CONFLICT",
            message="Could not save the evaluation due to a data integrity conflict.",
            status_code=409,
        )
    except Exception:
        conn.rollback()
        raise

    return {
        "response_id": response_id,
        "submitted": True,
        "message": "Thank you. Your evaluation has been submitted.",
    }
