"""API integration, security, upload, export, and backup/restore tests."""

from __future__ import annotations

import io

from app.db import connect_sqlite
from app.services.backup import create_backup, restore_backup
from tests.conftest import build_valid_payload


def test_public_endpoints_and_pages(client):
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/evaluate").status_code == 200
    assert client.get("/thank-you").status_code == 200
    assert client.get("/researcher/login").status_code == 200

    cfg = client.get("/api/v1/public/config").get_json()["data"]
    assert cfg["questionnaire_version"] == "1.0"
    assert cfg["active_app_count"] == 2

    q = client.get("/api/v1/questionnaire").get_json()["data"]
    assert q["total_items"] == 22
    assert len(q["sections"]) == 5


def test_submit_creates_exact_records_and_prevents_duplicates(client, app):
    payload = build_valid_payload(idempotency_key="retry-key-001")
    res1 = client.post("/api/v1/responses", json=payload)
    assert res1.status_code == 201
    rid = res1.get_json()["data"]["response_id"]

    # Retry with same idempotency_key must not create a second response
    res2 = client.post("/api/v1/responses", json=payload)
    assert res2.status_code == 200
    assert res2.get_json()["data"]["duplicate_prevented"] is True
    assert res2.get_json()["data"]["response_id"] == rid

    conn = connect_sqlite(app.config["DATABASE_PATH"])
    try:
        assert conn.execute("SELECT COUNT(*) AS c FROM response").fetchone()["c"] == 1
        assert conn.execute("SELECT COUNT(*) AS c FROM answer").fetchone()["c"] == 14
        assert conn.execute("SELECT COUNT(*) AS c FROM feedback").fetchone()["c"] == 2
    finally:
        conn.close()


def test_researcher_auth_csrf_and_unauthorised_rejection(client):
    assert client.get("/api/v1/admin/analytics/overview").status_code == 401
    assert client.get("/api/v1/admin/apps").status_code == 401
    assert client.get("/api/v1/admin/exports/responses.csv").status_code == 401
    assert client.get("/researcher/dashboard").status_code == 302

    # Generic login error
    bad = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401
    assert bad.get_json()["error"]["message"] == "Invalid username or password."

    # Login succeeds and exposes CSRF token, never password_hash
    ok = client.post("/api/v1/auth/login", json={"username": "admin", "password": "StrongPass123!"})
    assert ok.status_code == 200
    data = ok.get_json()["data"]
    assert "password_hash" not in data
    csrf = data["csrf_token"]

    # Mutating admin endpoint without CSRF header must fail with 403
    no_csrf = client.post("/api/v1/admin/apps", json={"name": "NoCsrfApp", "category": "Other"})
    assert no_csrf.status_code == 403
    assert no_csrf.get_json()["error"]["code"] == "CSRF_INVALID"

    # With CSRF header it succeeds
    with_csrf = client.post(
        "/api/v1/admin/apps",
        json={"name": "ValidApp", "category": "Education / Learning"},
        headers={"X-CSRF-Token": csrf},
    )
    assert with_csrf.status_code == 201


def test_login_rate_limiting(client):
    for _ in range(5):
        res = client.post("/api/v1/auth/login", json={"username": "admin", "password": "bad"})
        assert res.status_code == 401
    blocked = client.post("/api/v1/auth/login", json={"username": "admin", "password": "bad"})
    assert blocked.status_code == 429


def test_deactivate_app_hides_from_public_but_preserves_history(client, auth_headers):
    assert client.post("/api/v1/responses", json=build_valid_payload(app_id=1)).status_code == 201
    deact = client.patch(
        "/api/v1/admin/apps/1/status",
        json={"is_active": False},
        headers=auth_headers,
    )
    assert deact.status_code == 200
    assert deact.get_json()["data"]["is_active"] is False

    public_apps = client.get("/api/v1/apps").get_json()["data"]
    assert all(a["app_id"] != 1 for a in public_apps)

    # New submission for inactive app must be rejected
    rejected = client.post("/api/v1/responses", json=build_valid_payload(app_id=1))
    assert rejected.status_code == 422

    # Historic response still exists in researcher view
    summary = client.get("/api/v1/admin/apps/1/responses/summary").get_json()["data"]
    assert summary["response_count"] == 1


def test_logo_upload_validation(client, auth_headers):
    # Fake PNG containing text must be rejected via magic bytes check
    fake = (io.BytesIO(b"not really a png"), "evil.png")
    res_bad = client.post(
        "/api/v1/admin/apps/1/logo",
        data={"logo": fake},
        content_type="multipart/form-data",
        headers=auth_headers,
    )
    assert res_bad.status_code == 422

    # Valid minimal 1x1 PNG succeeds and serves back
    valid_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02"
        b"\x00\x01\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    res_ok = client.post(
        "/api/v1/admin/apps/1/logo",
        data={"logo": (io.BytesIO(valid_png), "logo.png")},
        content_type="multipart/form-data",
        headers=auth_headers,
    )
    assert res_ok.status_code == 200
    assert client.get("/api/v1/apps/1/logo").status_code == 200

    res_del = client.delete("/api/v1/admin/apps/1/logo", headers=auth_headers)
    assert res_del.status_code == 200
    assert client.get("/api/v1/apps/1/logo").status_code == 404


def test_compare_rejects_mismatched_questionnaire_versions(client, app, auth_headers):
    client.post("/api/v1/responses", json=build_valid_payload(app_id=1))
    client.post("/api/v1/responses", json=build_valid_payload(app_id=2))

    # Same version compares cleanly
    ok = client.get("/api/v1/admin/analytics/compare?app_ids=1,2")
    assert ok.status_code == 200
    assert len(ok.get_json()["data"]["apps"]) == 2

    # Mutate app 2 response version to simulate v2.0
    conn = connect_sqlite(app.config["DATABASE_PATH"])
    try:
        conn.execute("UPDATE response SET questionnaire_version = '2.0' WHERE app_id = 2")
        conn.commit()
    finally:
        conn.close()

    mismatch = client.get("/api/v1/admin/analytics/compare?app_ids=1,2")
    assert mismatch.status_code == 409
    assert mismatch.get_json()["error"]["code"] == "VERSION_MISMATCH"


def test_csv_export_sanitizes_formulas_and_omits_pii(client, auth_headers):
    payload = build_valid_payload(
        app_id=1,
        feedback=[
            {"question_id": 20, "text": "=SUM(1,1)"},
            {"question_id": 21, "text": "Better search bar"},
        ],
    )
    client.post("/api/v1/responses", json=payload)

    resp = client.get("/api/v1/admin/exports/responses.csv")
    assert resp.status_code == 200
    text = resp.get_data(as_text=True)
    assert "'=SUM(1,1)" in text
    assert "password_hash" not in text
    assert "email" not in text.lower()

    assert client.get("/api/v1/admin/exports/summary.csv").status_code == 200
    assert client.get("/api/v1/admin/exports/analysis.csv").status_code == 200


def test_sqlite_backup_and_restore(client, app, tmp_path):
    client.post("/api/v1/responses", json=build_valid_payload(app_id=1))
    backup_file = create_backup(app.config["DATABASE_PATH"], str(tmp_path / "backups"))
    assert backup_file.is_file()

    # Wipe responses in live DB
    conn = connect_sqlite(app.config["DATABASE_PATH"])
    try:
        conn.execute("DELETE FROM response")
        conn.commit()
        assert conn.execute("SELECT COUNT(*) AS c FROM response").fetchone()["c"] == 0
    finally:
        conn.close()

    restore_backup(str(backup_file), app.config["DATABASE_PATH"])
    conn = connect_sqlite(app.config["DATABASE_PATH"])
    try:
        assert conn.execute("SELECT COUNT(*) AS c FROM response").fetchone()["c"] == 1
        assert conn.execute("SELECT COUNT(*) AS c FROM answer").fetchone()["c"] == 14
    finally:
        conn.close()
