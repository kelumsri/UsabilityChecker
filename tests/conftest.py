"""Shared pytest fixtures for UsabilityCheck tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app import create_app
from app.db import connect_sqlite
from app.extensions import login_rate_limiter, submit_rate_limiter
from app.security import hash_password


@pytest.fixture()
def app(tmp_path: Path):
    login_rate_limiter.reset()
    submit_rate_limiter.reset()

    db_path = tmp_path / "test_usability.db"
    upload_dir = tmp_path / "uploads"
    backup_dir = tmp_path / "backups"

    application = create_app(
        {
            "FLASK_ENV": "testing",
            "TESTING": True,
            "DATABASE_PATH": str(db_path),
            "UPLOAD_FOLDER": str(upload_dir),
            "BACKUP_FOLDER": str(backup_dir),
            "LOGIN_RATE_LIMIT_MAX_ATTEMPTS": 5,
            "LOGIN_RATE_LIMIT_WINDOW_SECONDS": 60,
            "PUBLIC_SUBMIT_RATE_LIMIT_MAX": 100,
            "PUBLIC_SUBMIT_RATE_LIMIT_WINDOW_SECONDS": 60,
        }
    )

    conn = connect_sqlite(str(db_path))
    try:
        conn.execute(
            "INSERT INTO researcher (username, password_hash, is_active) VALUES (?, ?, 1)",
            ("admin", hash_password("StrongPass123!")),
        )
        conn.execute(
            "INSERT INTO app (name, category, description, is_active) VALUES (?, ?, ?, 1)",
            ("PickMe", "Transport / Ride-hailing", "Ride-hailing app"),
        )
        conn.execute(
            "INSERT INTO app (name, category, description, is_active) VALUES (?, ?, ?, 1)",
            ("ComBank", "Banking / Finance", "Banking app"),
        )
        conn.commit()
    finally:
        conn.close()

    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth_headers(client) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "StrongPass123!"},
    )
    assert res.status_code == 200
    token = res.get_json()["data"]["csrf_token"]
    return {"X-CSRF-Token": token}


def build_valid_payload(
    app_id: int = 1,
    usability: list[int] | None = None,
    satisfaction: list[int] | None = None,
    ci: list[int] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    u = usability if usability is not None else [4, 3, 5, 4, 3, 4, 2]
    s = satisfaction if satisfaction is not None else [4, 4, 3, 5]
    c = ci if ci is not None else [5, 4, 4]
    answers = []
    for idx, val in enumerate(u):
        answers.append({"question_id": 6 + idx, "value": val})
    for idx, val in enumerate(s):
        answers.append({"question_id": 13 + idx, "value": val})
    for idx, val in enumerate(c):
        answers.append({"question_id": 17 + idx, "value": val})

    payload: dict[str, Any] = {
        "app_id": app_id,
        "questionnaire_version": "1.0",
        "consent_given": True,
        "age_group": "25-34",
        "app_category": "Transport / Ride-hailing",
        "usage_duration": "1-2 years",
        "usage_frequency": "Daily",
        "answers": answers,
        "feedback": [
            {"question_id": 20, "text": "Finding trip history is slow."},
            {"question_id": 21, "text": "Simplify the menu layout."},
        ],
    }
    payload.update(overrides)
    return payload
