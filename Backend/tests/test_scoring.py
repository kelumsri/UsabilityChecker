"""Scoring accuracy tests matching SRS §15.3 (ST-01 through ST-06)."""

from __future__ import annotations

import math

from app.db import connect_sqlite
from app.services.scoring import aggregate_scores, score_single_response
from tests.conftest import build_valid_payload


def test_st01_st02_st03_exact_scores():
    # ST-01: Q6-Q12 = 4,3,5,4,3,4,2 -> 25/7 = 3.5714... (display 3.57)
    # ST-02: Q13-Q16 = 4,4,3,5 -> 4.00
    # ST-03: Q17-Q19 = 5,4,4 -> 13/3 = 4.3333... (display 4.33)
    answers = {
        6: 4, 7: 3, 8: 5, 9: 4, 10: 3, 11: 4, 12: 2,
        13: 4, 14: 4, 15: 3, 16: 5,
        17: 5, 18: 4, 19: 4,
    }
    result = score_single_response(answers)
    assert math.isclose(result["overall_usability_raw"], 25 / 7, rel_tol=1e-9)
    assert result["overall_usability"] == 3.57
    assert math.isclose(result["satisfaction_raw"], 4.0, rel_tol=1e-9)
    assert result["satisfaction"] == 4.00
    assert math.isclose(result["continued_intention_raw"], 13 / 3, rel_tol=1e-9)
    assert result["continued_intention"] == 4.33


def test_aggregate_low_score_flags_and_neutral_wording():
    responses = [
        {6: 4, 7: 2, 8: 2, 9: 4, 10: 3, 11: 4, 12: 1, 13: 3, 14: 3, 15: 3, 16: 3, 17: 4, 18: 4, 19: 4},
        {6: 5, 7: 2, 8: 3, 9: 4, 10: 4, 11: 4, 12: 2, 13: 4, 14: 4, 15: 4, 16: 4, 17: 4, 18: 4, 19: 4},
    ]
    agg = aggregate_scores(responses, low_score_threshold=3.0)
    flagged_keys = [d["key"] for d in agg["low_dimensions"]]
    assert set(flagged_keys) == {"error_recovery", "navigation", "findability"}
    for item in agg["low_dimensions"]:
        assert item["message"] == "Lower rating observed — review this area."
        assert item["n"] == 2


def test_missing_answers_not_treated_as_zero():
    partial = {6: 4, 7: 5}
    scored = score_single_response(partial)
    assert scored["overall_usability"] is None
    agg = aggregate_scores([partial], low_score_threshold=3.0)
    assert agg["dimensions"]["learnability"]["mean"] == 4.0
    assert agg["dimensions"]["learnability"]["n"] == 1
    assert agg["dimensions"]["findability"]["mean"] is None
    assert agg["dimensions"]["findability"]["n"] == 0


def test_st04_reject_out_of_range_likert(client, app):
    for bad_val in (0, 6):
        payload = build_valid_payload()
        payload["answers"][0]["value"] = bad_val
        res = client.post("/api/v1/responses", json=payload)
        assert res.status_code == 422
        assert res.get_json()["error"]["code"] == "VALIDATION_ERROR"

    conn = connect_sqlite(app.config["DATABASE_PATH"])
    try:
        assert conn.execute("SELECT COUNT(*) AS c FROM response").fetchone()["c"] == 0
        assert conn.execute("SELECT COUNT(*) AS c FROM answer").fetchone()["c"] == 0
    finally:
        conn.close()


def test_st05_reject_missing_required_likert_atomically(client, app):
    payload = build_valid_payload()
    payload["answers"] = [a for a in payload["answers"] if a["question_id"] != 7]
    res = client.post("/api/v1/responses", json=payload)
    assert res.status_code == 422
    details = res.get_json()["error"]["details"]
    assert any(d.get("question_id") == 7 and d.get("issue") == "required" for d in details)

    conn = connect_sqlite(app.config["DATABASE_PATH"])
    try:
        assert conn.execute("SELECT COUNT(*) AS c FROM response").fetchone()["c"] == 0
        assert conn.execute("SELECT COUNT(*) AS c FROM answer").fetchone()["c"] == 0
        assert conn.execute("SELECT COUNT(*) AS c FROM feedback").fetchone()["c"] == 0
    finally:
        conn.close()


def test_st06_reject_missing_consent(client):
    payload = build_valid_payload(consent_given=False)
    res = client.post("/api/v1/responses", json=payload)
    assert res.status_code == 422
    assert any(d.get("field") == "consent_given" for d in res.get_json()["error"]["details"])
