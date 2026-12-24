"""Statistical analysis engine for UsabilityCheck (SRS Section 9).

Supports:
- Descriptive statistics (n, missing_n, mean, sd, median, min, max, frequencies)
- Reliability (Cronbach's alpha) ONLY for multi-item constructs (Q13-Q16, Q17-Q19)
- Pearson correlation (and optional Spearman sensitivity) with 95% Fisher-z CI
- Linear regression Models 1 (H1), 2 (RQ4), and 3 (H2) with SE, 95% CI, p-values,
  R², adjusted R², F-statistic, VIF multicollinearity diagnostics, and residual checks
- Thematic summary counts for coded open-ended responses (Q20-Q22)

All statistics retain full precision internally and include sample-size warnings.
"""

from __future__ import annotations

import math
import sqlite3
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from app.schemas.validators import build_response_where
from migrations.seed_questions import (
    CONTINUED_INTENTION_QUESTION_IDS,
    SATISFACTION_QUESTION_IDS,
    USABILITY_DIMENSION_QUESTIONS,
    USABILITY_QUESTION_IDS,
)

DIM_COLUMNS = [slug for _, (slug, _) in USABILITY_DIMENSION_QUESTIONS.items()]
DIM_LABELS = {slug: label for _, (slug, label) in USABILITY_DIMENSION_QUESTIONS.items()}


def _clean_float(value: Any, decimals: int | None = None) -> float | None:
    if value is None:
        return None
    f = float(value)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, decimals) if decimals is not None else f


def load_analysis_dataframe(
    conn: sqlite3.Connection,
    filters: dict[str, Any],
) -> pd.DataFrame:
    """Load filtered responses joined with wide-format Q6-Q19 scores into a DataFrame."""
    where_sql, params = build_response_where(filters, alias="r")
    resp_rows = conn.execute(
        f"""
        SELECT r.response_id, r.app_id, a.name AS app_name, r.questionnaire_version,
               r.age_group, r.app_category, r.usage_duration, r.usage_frequency, r.submitted_at
        FROM response r
        JOIN app a ON a.app_id = r.app_id
        {where_sql}
        ORDER BY r.response_id ASC
        """,
        params,
    ).fetchall()

    if not resp_rows:
        return pd.DataFrame()

    resp_ids = [int(r["response_id"]) for r in resp_rows]
    placeholders = ",".join("?" for _ in resp_ids)
    ans_rows = conn.execute(
        f"""
        SELECT response_id, question_id, value
        FROM answer
        WHERE response_id IN ({placeholders})
        """,
        resp_ids,
    ).fetchall()

    ans_by_resp: dict[int, dict[int, int]] = {}
    for ar in ans_rows:
        ans_by_resp.setdefault(int(ar["response_id"]), {})[int(ar["question_id"])] = int(ar["value"])

    records: list[dict[str, Any]] = []
    for r in resp_rows:
        rid = int(r["response_id"])
        amap = ans_by_resp.get(rid, {})
        rec: dict[str, Any] = {
            "response_id": rid,
            "app_id": int(r["app_id"]),
            "app_name": r["app_name"],
            "questionnaire_version": r["questionnaire_version"],
            "age_group": r["age_group"],
            "app_category": r["app_category"],
            "usage_duration": r["usage_duration"],
            "usage_frequency": r["usage_frequency"],
            "submitted_at": r["submitted_at"],
        }
        for qid in range(6, 20):
            rec[f"q{qid}"] = float(amap[qid]) if qid in amap else np.nan
        for qid in USABILITY_QUESTION_IDS:
            slug, _ = USABILITY_DIMENSION_QUESTIONS[qid]
            rec[slug] = rec[f"q{qid}"]

        u_vals = [rec[f"q{q}"] for q in USABILITY_QUESTION_IDS]
        rec["overall_usability"] = float(np.mean(u_vals)) if all(not np.isnan(v) for v in u_vals) else np.nan

        s_vals = [rec[f"q{q}"] for q in SATISFACTION_QUESTION_IDS]
        rec["satisfaction"] = float(np.mean(s_vals)) if all(not np.isnan(v) for v in s_vals) else np.nan

        c_vals = [rec[f"q{q}"] for q in CONTINUED_INTENTION_QUESTION_IDS]
        rec["continued_usage_intention"] = (
            float(np.mean(c_vals)) if all(not np.isnan(v) for v in c_vals) else np.nan
        )
        records.append(rec)

    return pd.DataFrame(records)


def _sample_warning(n: int, target_n: int, contingency_n: int) -> str | None:
    if n == 0:
        return "No responses match the selected filters."
    if n < contingency_n:
        return (
            f"Sample size (n={n}) is below the contingency minimum ({contingency_n}) "
            f"and planned target ({target_n}). Interpret results with caution."
        )
    if n < target_n:
        return (
            f"Sample size (n={n}) meets the contingency minimum ({contingency_n}) "
            f"but is below the planned target ({target_n})."
        )
    return None


def compute_descriptive_statistics(
    df: pd.DataFrame,
    app_id: int | None = None,
    target_n: int = 150,
    contingency_n: int = 100,
) -> dict[str, Any]:
    """Compute descriptive stats for rating variables and frequencies for demographics."""
    total_n = int(len(df))
    numeric_vars = (
        [(slug, DIM_LABELS[slug]) for slug in DIM_COLUMNS]
        + [
            ("overall_usability", "Overall usability index"),
            ("satisfaction", "User satisfaction"),
            ("continued_usage_intention", "Continued usage intention"),
        ]
    )

    summaries: list[dict[str, Any]] = []
    for col, label in numeric_vars:
        if df.empty or col not in df.columns:
            summaries.append(
                {
                    "variable": col,
                    "label": label,
                    "app_id": app_id,
                    "n": 0,
                    "missing_n": total_n,
                    "mean": None,
                    "sd": None,
                    "median": None,
                    "min": None,
                    "max": None,
                }
            )
            continue
        series = df[col].dropna()
        n = int(series.shape[0])
        summaries.append(
            {
                "variable": col,
                "label": label,
                "app_id": app_id,
                "n": n,
                "missing_n": total_n - n,
                "mean": _clean_float(series.mean()) if n > 0 else None,
                "sd": _clean_float(series.std(ddof=1)) if n > 1 else None,
                "median": _clean_float(series.median()) if n > 0 else None,
                "min": _clean_float(series.min()) if n > 0 else None,
                "max": _clean_float(series.max()) if n > 0 else None,
            }
        )

    freq_cols = ["age_group", "app_category", "usage_duration", "usage_frequency", "app_name"]
    frequencies: dict[str, list[dict[str, Any]]] = {}
    for col in freq_cols:
        if df.empty or col not in df.columns:
            frequencies[col] = []
            continue
        counts = df[col].value_counts(dropna=False)
        frequencies[col] = [
            {
                "value": str(k),
                "count": int(v),
                "percentage": _clean_float((int(v) / total_n) * 100.0, 2) if total_n > 0 else 0.0,
            }
            for k, v in counts.items()
        ]

    return {
        "total_n": total_n,
        "app_id": app_id,
        "warning": _sample_warning(total_n, target_n, contingency_n),
        "numeric_summary": summaries,
        "frequencies": frequencies,
    }


def _cronbach_alpha(matrix: pd.DataFrame) -> tuple[float | None, int, int, str]:
    """Compute Cronbach's alpha on complete cases for a multi-item construct."""
    clean = matrix.dropna()
    n = int(clean.shape[0])
    k = int(clean.shape[1])
    if k < 2:
        return None, n, k, "Cronbach's alpha requires at least 2 items."
    if n < 2:
        return None, n, k, "Insufficient complete responses (need at least 2)."

    item_vars = clean.var(axis=0, ddof=1)
    total_scores = clean.sum(axis=1)
    total_var = float(total_scores.var(ddof=1))
    if total_var == 0.0:
        return None, n, k, "Total score variance is zero; alpha is undefined."

    alpha = (k / (k - 1.0)) * (1.0 - float(item_vars.sum()) / total_var)
    if math.isnan(alpha) or math.isinf(alpha):
        return None, n, k, "Alpha could not be computed due to degenerate variance."

    if alpha >= 0.90:
        note = "Excellent internal consistency (>= 0.90)."
    elif alpha >= 0.80:
        note = "Good internal consistency (>= 0.80)."
    elif alpha >= 0.70:
        note = "Acceptable internal consistency relative to the 0.70 reference guideline."
    else:
        note = (
            "Below the 0.70 reference guideline; review item wording or sample size "
            "before drawing conclusions."
        )
    return float(alpha), n, k, note


def compute_reliability(
    df: pd.DataFrame,
    target_n: int = 150,
    contingency_n: int = 100,
) -> dict[str, Any]:
    """Compute Cronbach's alpha ONLY for multi-item constructs (SRS §8.5, §9.3)."""
    constructs = [
        ("satisfaction", "User Satisfaction", [f"q{q}" for q in SATISFACTION_QUESTION_IDS], SATISFACTION_QUESTION_IDS),
        (
            "continued_usage_intention",
            "Continued Usage Intention",
            [f"q{q}" for q in CONTINUED_INTENTION_QUESTION_IDS],
            CONTINUED_INTENTION_QUESTION_IDS,
        ),
    ]
    results: list[dict[str, Any]] = []
    total_n = int(len(df))

    for key, label, cols, item_ids in constructs:
        if df.empty:
            results.append(
                {
                    "construct": key,
                    "label": label,
                    "item_ids": item_ids,
                    "k": len(item_ids),
                    "n": 0,
                    "cronbach_alpha": None,
                    "threshold_reference": 0.70,
                    "interpretation_note": "No responses available for reliability calculation.",
                }
            )
            continue
        alpha, n, k, note = _cronbach_alpha(df[cols])
        results.append(
            {
                "construct": key,
                "label": label,
                "item_ids": item_ids,
                "k": k,
                "n": n,
                "cronbach_alpha": _clean_float(alpha),
                "threshold_reference": 0.70,
                "interpretation_note": note,
            }
        )

    return {
        "total_n": total_n,
        "warning": _sample_warning(total_n, target_n, contingency_n),
        "constructs": results,
        "excluded_note": (
            "Individual single-item usability dimensions (Q6-Q12) are excluded because "
            "Cronbach's alpha cannot be calculated for single-item measures (SRS §8.5)."
        ),
    }


def _fisher_z_ci(r: float, n: int, confidence: float = 0.95) -> tuple[float | None, float | None]:
    if n <= 3 or abs(r) >= 1.0:
        return None, None
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3)
    z_crit = float(stats.norm.ppf(1.0 - (1.0 - confidence) / 2.0))
    return math.tanh(z - z_crit * se), math.tanh(z + z_crit * se)


def _pair_correlation(
    df: pd.DataFrame, x_col: str, y_col: str, method: str = "pearson"
) -> dict[str, Any]:
    if df.empty or x_col not in df.columns or y_col not in df.columns:
        return {
            "variable_x": x_col,
            "variable_y": y_col,
            "n": 0,
            "pearson_r": None,
            "r": None,
            "p_value": None,
            "ci_lower": None,
            "ci_upper": None,
            "method": method,
            "note": "No data available.",
        }

    pair = df[[x_col, y_col]].dropna()
    n = int(pair.shape[0])
    if n < 3:
        return {
            "variable_x": x_col,
            "variable_y": y_col,
            "n": n,
            "pearson_r": None,
            "r": None,
            "p_value": None,
            "ci_lower": None,
            "ci_upper": None,
            "method": method,
            "note": "Insufficient complete pairs (need at least 3).",
        }

    x = pair[x_col].to_numpy(dtype=float)
    y = pair[y_col].to_numpy(dtype=float)
    if np.std(x) == 0.0 or np.std(y) == 0.0:
        return {
            "variable_x": x_col,
            "variable_y": y_col,
            "n": n,
            "pearson_r": None,
            "r": None,
            "p_value": None,
            "ci_lower": None,
            "ci_upper": None,
            "method": method,
            "note": "Constant variable encountered; correlation is undefined.",
        }

    if method == "spearman":
        res = stats.spearmanr(x, y)
        r_val = float(res.statistic)
        p_val = float(res.pvalue)
    else:
        r_val, p_val = stats.pearsonr(x, y)
        r_val, p_val = float(r_val), float(p_val)

    ci_lo, ci_hi = _fisher_z_ci(r_val, n)
    return {
        "variable_x": x_col,
        "variable_y": y_col,
        "n": n,
        "pearson_r": _clean_float(r_val) if method == "pearson" else None,
        "r": _clean_float(r_val),
        "p_value": _clean_float(p_val),
        "ci_lower": _clean_float(ci_lo),
        "ci_upper": _clean_float(ci_hi),
        "method": method,
        "note": "Correlation indicates association, not causation.",
    }


def compute_correlations(
    df: pd.DataFrame,
    method: str = "pearson",
    target_n: int = 150,
    contingency_n: int = 100,
) -> dict[str, Any]:
    """Compute required RQ1, H1, H2, and RQ4 correlations plus correlation matrix."""
    selected_method = method.lower() if method and method.lower() in {"pearson", "spearman"} else "pearson"
    total_n = int(len(df))

    dim_vs_satisfaction = [
        _pair_correlation(df, col, "satisfaction", selected_method) for col in DIM_COLUMNS
    ]
    ranked_dims = sorted(
        dim_vs_satisfaction,
        key=lambda item: abs(item["r"]) if item["r"] is not None else -1.0,
        reverse=True,
    )

    overall_vs_satisfaction = _pair_correlation(df, "overall_usability", "satisfaction", selected_method)
    satisfaction_vs_ci = _pair_correlation(
        df, "satisfaction", "continued_usage_intention", selected_method
    )

    matrix_cols = DIM_COLUMNS + ["overall_usability", "satisfaction", "continued_usage_intention"]
    matrix: dict[str, dict[str, float | None]] = {}
    if not df.empty:
        corr_df = df[matrix_cols].corr(method=selected_method)
        for row_col in matrix_cols:
            matrix[row_col] = {col: _clean_float(corr_df.loc[row_col, col]) for col in matrix_cols}

    return {
        "method": selected_method,
        "total_n": total_n,
        "warning": _sample_warning(total_n, target_n, contingency_n),
        "dimension_vs_satisfaction": ranked_dims,
        "overall_usability_vs_satisfaction": overall_vs_satisfaction,
        "satisfaction_vs_continued_intention": satisfaction_vs_ci,
        "matrix_variables": matrix_cols,
        "matrix": matrix,
        "caveat": (
            "Associations do not prove causality. With a cross-sectional convenience/snowball "
            "sample, findings should not be generalised to all Sri Lankan app users without qualification."
        ),
    }


def _compute_vif(X_no_const: np.ndarray, names: list[str]) -> dict[str, float | None]:
    """Compute Variance Inflation Factor (VIF) for each predictor when p >= 2."""
    p = X_no_const.shape[1]
    if p < 2:
        return {}
    vifs: dict[str, float | None] = {}
    for j, name in enumerate(names):
        y = X_no_const[:, j]
        others = np.delete(X_no_const, j, axis=1)
        design = np.column_stack([np.ones(others.shape[0]), others])
        beta, *_ = np.linalg.lstsq(design, y, rcond=None)
        y_hat = design @ beta
        ss_tot = float(np.sum((y - np.mean(y)) ** 2))
        ss_res = float(np.sum((y - y_hat) ** 2))
        if ss_tot == 0.0:
            vifs[name] = None
        else:
            r2 = 1.0 - (ss_res / ss_tot)
            vifs[name] = None if r2 >= 0.999999 else _clean_float(1.0 / (1.0 - r2))
    return vifs


def _fit_ols(
    df: pd.DataFrame,
    model_id: str,
    title: str,
    dependent: str,
    predictors: list[str],
    purpose: str,
) -> dict[str, Any]:
    """Fit an ordinary least squares (OLS) linear regression with full inference & diagnostics."""
    cols = [dependent] + predictors
    if df.empty:
        return {
            "model_id": model_id,
            "title": title,
            "purpose": purpose,
            "dependent": dependent,
            "predictors": predictors,
            "n": 0,
            "error": "No responses match the selected filters.",
        }

    clean = df[cols].dropna()
    n = int(clean.shape[0])
    p = len(predictors)
    df_resid = n - p - 1
    if df_resid <= 0:
        return {
            "model_id": model_id,
            "title": title,
            "purpose": purpose,
            "dependent": dependent,
            "predictors": predictors,
            "n": n,
            "error": f"Insufficient complete cases (n={n}) for {p} predictor(s); need at least {p + 2}.",
        }

    y = clean[dependent].to_numpy(dtype=float)
    X_raw = clean[predictors].to_numpy(dtype=float)
    X = np.column_stack([np.ones(n), X_raw])
    term_names = ["intercept"] + predictors

    # Check rank to avoid singular inversion issues.
    rank = int(np.linalg.matrix_rank(X))
    if rank < X.shape[1]:
        return {
            "model_id": model_id,
            "title": title,
            "purpose": purpose,
            "dependent": dependent,
            "predictors": predictors,
            "n": n,
            "error": "Perfect multicollinearity or zero variance among predictors prevents OLS estimation.",
        }

    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    y_hat = X @ beta
    residuals = y - y_hat

    ss_res = float(np.sum(residuals ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    ss_reg = ss_tot - ss_res
    mse = ss_res / df_resid

    r_squared = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
    adj_r_squared = 1.0 - (1.0 - r_squared) * (n - 1) / df_resid if ss_tot > 0 else 0.0

    xtx_inv = np.linalg.inv(X.T @ X)
    cov_beta = mse * xtx_inv
    se_beta = np.sqrt(np.maximum(np.diag(cov_beta), 0.0))

    t_crit = float(stats.t.ppf(0.975, df=df_resid))
    coefficients: dict[str, float | None] = {}
    standard_errors: dict[str, float | None] = {}
    t_statistics: dict[str, float | None] = {}
    p_values: dict[str, float | None] = {}
    confidence_intervals: dict[str, dict[str, float | None]] = {}

    for idx, name in enumerate(term_names):
        b = float(beta[idx])
        se = float(se_beta[idx])
        if se == 0.0:
            t_val = None
            p_val = None
        else:
            t_val = b / se
            p_val = float(2.0 * stats.t.sf(abs(t_val), df=df_resid))
        coefficients[name] = _clean_float(b)
        standard_errors[name] = _clean_float(se)
        t_statistics[name] = _clean_float(t_val)
        p_values[name] = _clean_float(p_val)
        confidence_intervals[name] = {
            "lower": _clean_float(b - t_crit * se),
            "upper": _clean_float(b + t_crit * se),
        }

    f_stat = (ss_reg / p) / mse if mse > 0 else None
    f_p_value = float(stats.f.sf(f_stat, p, df_resid)) if f_stat is not None else None

    # Basic diagnostics: residual summary, normality check, Cook's distance, and VIF.
    hat_diag = np.einsum("ij,jk,ik->i", X, xtx_inv, X)
    denom = np.maximum(1.0 - hat_diag, 1e-12)
    cooks_d = (residuals ** 2 / ((p + 1) * max(mse, 1e-12))) * (hat_diag / (denom ** 2))
    influential_count = int(np.sum(cooks_d > (4.0 / n)))

    shapiro_p = None
    if 3 <= n <= 5000 and float(np.std(residuals)) > 0:
        _, shapiro_p = stats.shapiro(residuals)
        shapiro_p = float(shapiro_p)

    # Durbin-Watson autocorrelation indicator
    dw = None
    if n >= 3 and ss_res > 0:
        dw = float(np.sum(np.diff(residuals) ** 2) / ss_res)

    return {
        "model_id": model_id,
        "title": title,
        "purpose": purpose,
        "dependent": dependent,
        "predictors": predictors,
        "n": n,
        "df_residual": df_resid,
        "coefficients": coefficients,
        "standard_errors": standard_errors,
        "t_statistics": t_statistics,
        "p_values": p_values,
        "confidence_intervals": confidence_intervals,
        "r_squared": _clean_float(r_squared),
        "adjusted_r_squared": _clean_float(adj_r_squared),
        "f_statistic": _clean_float(f_stat),
        "f_p_value": _clean_float(f_p_value),
        "diagnostics": {
            "residual_mean": _clean_float(np.mean(residuals)),
            "residual_std": _clean_float(np.std(residuals, ddof=1)) if n > 1 else None,
            "rmse": _clean_float(math.sqrt(mse)),
            "shapiro_wilk_p": _clean_float(shapiro_p),
            "durbin_watson": _clean_float(dw),
            "max_cooks_distance": _clean_float(np.max(cooks_d)),
            "influential_points_count": influential_count,
            "vif": _compute_vif(X_raw, predictors),
        },
        "caveat": (
            "Regression coefficients represent statistical associations, not causation. "
            "Check multicollinearity (VIF > 5 indicates caution) and sample adequacy."
        ),
    }


def compute_regressions(
    df: pd.DataFrame,
    selected_models: list[str] | None = None,
    target_n: int = 150,
    contingency_n: int = 100,
) -> dict[str, Any]:
    """Run approved regression models (SRS §9.5): Model 1 (H1), Model 2 (RQ4), Model 3 (H2)."""
    specs = [
        (
            "model_1",
            "Model 1 — H1: Perceived Usability → Satisfaction",
            "satisfaction",
            ["overall_usability"],
            "Test whether overall perceived usability is positively associated with satisfaction.",
        ),
        (
            "model_2",
            "Model 2 — RQ4: Usability Dimensions → Satisfaction",
            "satisfaction",
            DIM_COLUMNS,
            "Explore which usability dimensions contribute most strongly when considered together.",
        ),
        (
            "model_3",
            "Model 3 — H2: Satisfaction → Continued Usage Intention",
            "continued_usage_intention",
            ["satisfaction"],
            "Test whether user satisfaction is positively associated with continued usage intention.",
        ),
    ]
    allowed = set(selected_models) if selected_models else {s[0] for s in specs}
    models = [
        _fit_ols(df, mid, title, dep, preds, purpose)
        for mid, title, dep, preds, purpose in specs
        if mid in allowed
    ]
    total_n = int(len(df))
    return {
        "total_n": total_n,
        "warning": _sample_warning(total_n, target_n, contingency_n),
        "models": models,
    }


def compute_thematic_summary(
    conn: sqlite3.Connection,
    filters: dict[str, Any],
) -> dict[str, Any]:
    """Return theme frequency counts per open-ended question (Q20-Q22)."""
    where_sql, params = build_response_where(filters, alias="r")
    rows = conn.execute(
        f"""
        SELECT f.question_id, q.text AS question_text,
               COALESCE(NULLIF(TRIM(f.theme), ''), 'Uncoded') AS theme,
               COUNT(*) AS count
        FROM feedback f
        JOIN response r ON r.response_id = f.response_id
        JOIN question q ON q.question_id = f.question_id
        {where_sql}
        GROUP BY f.question_id, q.text, theme
        ORDER BY f.question_id ASC, count DESC, theme ASC
        """,
        params,
    ).fetchall()

    totals_by_q: dict[int, int] = {}
    coded_totals_by_q: dict[int, int] = {}
    for r in rows:
        qid = int(r["question_id"])
        cnt = int(r["count"])
        totals_by_q[qid] = totals_by_q.get(qid, 0) + cnt
        if r["theme"] != "Uncoded":
            coded_totals_by_q[qid] = coded_totals_by_q.get(qid, 0) + cnt

    items: list[dict[str, Any]] = []
    for r in rows:
        qid = int(r["question_id"])
        cnt = int(r["count"])
        coded_total = coded_totals_by_q.get(qid, 0)
        is_coded = r["theme"] != "Uncoded"
        pct_coded = (
            _clean_float((cnt / coded_total) * 100.0, 2) if (is_coded and coded_total > 0) else None
        )
        items.append(
            {
                "question_id": qid,
                "question_text": r["question_text"],
                "theme": r["theme"],
                "count": cnt,
                "total_responses_for_question": totals_by_q.get(qid, 0),
                "percentage_of_coded_responses": pct_coded,
            }
        )

    return {
        "themes": items,
        "note": (
            "Thematic coding is performed by the researcher. Counts reflect coded entries "
            "and do not represent automated sentiment or causal claims."
        ),
    }
