"""Statistical analysis accuracy tests (SRS Section 9)."""

from __future__ import annotations

import math

import numpy as np

from tests.conftest import build_valid_payload


def _seed_synthetic(client):
    # Create 20 deterministic correlated responses so alpha, r, and regression are well-conditioned.
    rows = [
        ([5, 5, 4, 5, 5, 4, 4], [5, 5, 4, 5], [5, 5, 5]),
        ([4, 4, 4, 4, 3, 4, 3], [4, 4, 4, 4], [4, 4, 5]),
        ([2, 2, 1, 2, 2, 2, 1], [2, 1, 2, 2], [2, 1, 2]),
        ([3, 3, 3, 3, 3, 3, 2], [3, 3, 3, 3], [3, 3, 3]),
        ([5, 4, 5, 5, 4, 5, 4], [5, 4, 5, 5], [5, 4, 5]),
        ([1, 2, 1, 2, 1, 1, 1], [1, 2, 1, 1], [1, 1, 2]),
        ([4, 3, 4, 3, 4, 3, 3], [4, 3, 4, 4], [4, 4, 3]),
        ([2, 3, 2, 2, 3, 2, 2], [2, 2, 3, 2], [2, 3, 2]),
        ([3, 4, 3, 4, 3, 4, 3], [4, 4, 3, 4], [4, 3, 4]),
        ([5, 5, 5, 4, 5, 5, 5], [5, 5, 5, 4], [5, 5, 4]),
        ([2, 1, 2, 2, 1, 2, 1], [1, 2, 2, 1], [2, 2, 1]),
        ([4, 4, 3, 5, 4, 4, 3], [4, 4, 4, 5], [4, 5, 4]),
        ([3, 2, 3, 3, 2, 3, 2], [3, 2, 3, 3], [3, 2, 3]),
        ([4, 5, 4, 4, 5, 4, 4], [5, 4, 5, 4], [5, 4, 5]),
        ([3, 3, 2, 4, 3, 3, 2], [3, 3, 3, 4], [3, 4, 3]),
    ]
    for i, (u, s, c) in enumerate(rows):
        app_id = 1 if i % 2 == 0 else 2
        res = client.post("/api/v1/responses", json=build_valid_payload(app_id=app_id, usability=u, satisfaction=s, ci=c))
        assert res.status_code == 201
    return rows


def test_descriptive_reliability_correlation_and_regression(client, auth_headers):
    rows = _seed_synthetic(client)

    # Descriptive
    desc_res = client.post("/api/v1/admin/analysis/descriptive", json={}, headers=auth_headers)
    assert desc_res.status_code == 200
    desc = desc_res.get_json()["data"]
    assert desc["total_n"] == len(rows)
    assert desc["warning"] is not None  # n=15 < 100 contingency minimum

    # Manual check for overall_usability mean
    expected_u_means = [np.mean(r[0]) for r in rows]
    overall_item = next(x for x in desc["numeric_summary"] if x["variable"] == "overall_usability")
    assert math.isclose(overall_item["mean"], float(np.mean(expected_u_means)), rel_tol=1e-6)

    # Reliability (Cronbach's alpha) — ONLY multi-item constructs
    rel_res = client.post("/api/v1/admin/analysis/reliability", json={}, headers=auth_headers)
    assert rel_res.status_code == 200
    rel = rel_res.get_json()["data"]
    construct_names = [c["construct"] for c in rel["constructs"]]
    assert construct_names == ["satisfaction", "continued_usage_intention"]

    sat_mat = np.array([r[1] for r in rows], dtype=float)
    k = sat_mat.shape[1]
    expected_alpha = (k / (k - 1)) * (1 - np.sum(np.var(sat_mat, axis=0, ddof=1)) / np.var(np.sum(sat_mat, axis=1), ddof=1))
    sat_rel = rel["constructs"][0]
    assert math.isclose(sat_rel["cronbach_alpha"], float(expected_alpha), rel_tol=1e-6)

    # Correlations
    corr_res = client.post("/api/v1/admin/analysis/correlation", json={"method": "pearson"}, headers=auth_headers)
    assert corr_res.status_code == 200
    corr = corr_res.get_json()["data"]
    h1_corr = corr["overall_usability_vs_satisfaction"]
    assert h1_corr["r"] > 0.90
    assert h1_corr["p_value"] < 0.001
    assert h1_corr["ci_lower"] is not None and h1_corr["ci_upper"] is not None

    # Stored analysis run retrieval (API-032)
    run_id = corr["analysis_id"]
    run_res = client.get(f"/api/v1/admin/analysis/runs/{run_id}")
    assert run_res.status_code == 200
    assert run_res.get_json()["data"]["analysis_type"] == "correlation_pearson"

    # Regression Models 1, 2, 3
    reg_res = client.post("/api/v1/admin/analysis/regression", json={}, headers=auth_headers)
    assert reg_res.status_code == 200
    models = {m["model_id"]: m for m in reg_res.get_json()["data"]["models"]}
    assert set(models.keys()) == {"model_1", "model_2", "model_3"}
    assert models["model_1"]["r_squared"] > 0.85
    assert models["model_3"]["r_squared"] > 0.85
    assert "vif" in models["model_2"]["diagnostics"]


def test_thematic_coding_and_summary(client, auth_headers):
    client.post("/api/v1/responses", json=build_valid_payload(app_id=1))
    fb_list = client.get("/api/v1/admin/feedback").get_json()["data"]
    q20_item = next(f for f in fb_list if f["question_id"] == 20)

    tag_res = client.patch(
        f"/api/v1/admin/feedback/{q20_item['feedback_id']}/theme",
        json={"theme": "Navigation"},
        headers=auth_headers,
    )
    assert tag_res.status_code == 200
    assert tag_res.get_json()["data"]["theme"] == "Navigation"

    summary = client.get("/api/v1/admin/analysis/feedback-themes").get_json()["data"]
    assert any(t["question_id"] == 20 and t["theme"] == "Navigation" and t["count"] == 1 for t in summary["themes"])
