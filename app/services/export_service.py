"""CSV export generation for UsabilityCheck (FR-025, API-034..API-036).

Respects active filters, omits any secrets/researcher credentials/PII,
and neutralises spreadsheet formula injection prefixes.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from typing import Any

from app.schemas.validators import build_response_where
from app.services.scoring import aggregate_scores, score_single_response
from app.services.statistics import (
    compute_correlations,
    compute_descriptive_statistics,
    compute_regressions,
    compute_reliability,
    compute_thematic_summary,
    load_analysis_dataframe,
)
from migrations.seed_questions import USABILITY_DIMENSION_QUESTIONS


def _safe_csv_cell(value: Any) -> Any:
    """Prevent CSV formula injection when opened in Excel/Sheets."""
    if value is None:
        return ""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _to_csv_string(headers: list[str], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_safe_csv_cell(cell) for cell in row])
    return buf.getvalue()


def export_responses_csv(conn: sqlite3.Connection, filters: dict[str, Any]) -> str:
    """Export filtered anonymous response-level raw answers, scores, and open feedback."""
    where_sql, params = build_response_where(filters, alias="r")
    resp_rows = conn.execute(
        f"""
        SELECT r.response_id, r.app_id, a.name AS app_name, r.questionnaire_version,
               r.age_group, r.app_category, r.app_name_other, r.usage_duration,
               r.usage_frequency, r.consent_given, r.submitted_at
        FROM response r
        JOIN app a ON a.app_id = r.app_id
        {where_sql}
        ORDER BY r.response_id ASC
        """,
        params,
    ).fetchall()

    ans_map: dict[int, dict[int, int]] = {}
    fb_map: dict[int, dict[int, tuple[str, str]]] = {}
    if resp_rows:
        ids = [int(r["response_id"]) for r in resp_rows]
        placeholders = ",".join("?" for _ in ids)
        for ar in conn.execute(
            f"SELECT response_id, question_id, value FROM answer WHERE response_id IN ({placeholders})",
            ids,
        ).fetchall():
            ans_map.setdefault(int(ar["response_id"]), {})[int(ar["question_id"])] = int(ar["value"])
        for fr in conn.execute(
            f"SELECT response_id, question_id, text, theme FROM feedback WHERE response_id IN ({placeholders})",
            ids,
        ).fetchall():
            fb_map.setdefault(int(fr["response_id"]), {})[int(fr["question_id"])] = (
                fr["text"] or "",
                fr["theme"] or "",
            )

    headers = [
        "response_id",
        "submitted_at",
        "questionnaire_version",
        "app_id",
        "app_name",
        "app_category",
        "app_name_other",
        "age_group",
        "usage_duration",
        "usage_frequency",
        "consent_given",
    ]
    for qid in range(6, 20):
        dim_slug = USABILITY_DIMENSION_QUESTIONS[qid][0] if qid in USABILITY_DIMENSION_QUESTIONS else ""
        headers.append(f"q{qid}_{dim_slug}" if dim_slug else f"q{qid}")
    headers.extend(
        [
            "overall_usability",
            "satisfaction_score",
            "continued_usage_intention",
            "q20_biggest_difficulty",
            "q20_theme",
            "q21_improve_first",
            "q21_theme",
            "q22_additional_comment",
            "q22_theme",
        ]
    )

    rows: list[list[Any]] = []
    for r in resp_rows:
        rid = int(r["response_id"])
        amap = ans_map.get(rid, {})
        fmap = fb_map.get(rid, {})
        scores = score_single_response(amap)
        row: list[Any] = [
            rid,
            r["submitted_at"],
            r["questionnaire_version"],
            r["app_id"],
            r["app_name"],
            r["app_category"],
            r["app_name_other"] or "",
            r["age_group"],
            r["usage_duration"],
            r["usage_frequency"],
            int(r["consent_given"]),
        ]
        for qid in range(6, 20):
            row.append(amap.get(qid, ""))
        row.extend(
            [
                scores["overall_usability"] if scores["overall_usability"] is not None else "",
                scores["satisfaction"] if scores["satisfaction"] is not None else "",
                scores["continued_intention"] if scores["continued_intention"] is not None else "",
                fmap.get(20, ("", ""))[0],
                fmap.get(20, ("", ""))[1],
                fmap.get(21, ("", ""))[0],
                fmap.get(21, ("", ""))[1],
                fmap.get(22, ("", ""))[0],
                fmap.get(22, ("", ""))[1],
            ]
        )
        rows.append(row)

    return _to_csv_string(headers, rows)


def export_summary_csv(
    conn: sqlite3.Connection,
    filters: dict[str, Any],
    low_score_threshold: float = 3.0,
) -> str:
    """Export filtered aggregate score and descriptive summary as CSV."""
    df = load_analysis_dataframe(conn, filters)
    desc = compute_descriptive_statistics(df, app_id=filters.get("app_id"))

    # Also compute overall & dimension flags using the scoring engine
    responses_answers: list[dict[int, int]] = []
    if not df.empty:
        for _, row in df.iterrows():
            amap = {q: int(row[f"q{q}"]) for q in range(6, 20) if row[f"q{q}"] == row[f"q{q}"]}
            responses_answers.append(amap)
    agg = aggregate_scores(responses_answers, low_score_threshold=low_score_threshold)

    headers = [
        "variable",
        "label",
        "n",
        "missing_n",
        "mean",
        "sd",
        "median",
        "min",
        "max",
        "below_threshold",
        "threshold",
        "flag_note",
    ]
    rows: list[list[Any]] = []
    for item in desc["numeric_summary"]:
        var = item["variable"]
        dim_meta = agg["dimensions"].get(var)
        below = dim_meta["below_threshold"] if dim_meta else ""
        note = dim_meta["note"] if dim_meta and dim_meta["note"] else ""
        rows.append(
            [
                var,
                item["label"],
                item["n"],
                item["missing_n"],
                round(item["mean"], 4) if item["mean"] is not None else "",
                round(item["sd"], 4) if item["sd"] is not None else "",
                round(item["median"], 4) if item["median"] is not None else "",
                round(item["min"], 4) if item["min"] is not None else "",
                round(item["max"], 4) if item["max"] is not None else "",
                below,
                low_score_threshold if dim_meta else "",
                note,
            ]
        )
    return _to_csv_string(headers, rows)


def export_analysis_csv(
    conn: sqlite3.Connection,
    filters: dict[str, Any],
    target_n: int = 150,
    contingency_n: int = 100,
) -> str:
    """Export reliability, correlation, regression, and thematic results as structured CSV."""
    df = load_analysis_dataframe(conn, filters)
    rel = compute_reliability(df, target_n=target_n, contingency_n=contingency_n)
    corr = compute_correlations(df, method="pearson", target_n=target_n, contingency_n=contingency_n)
    reg = compute_regressions(df, target_n=target_n, contingency_n=contingency_n)
    themes = compute_thematic_summary(conn, filters)

    headers = ["section", "item", "metric", "value", "n", "p_value", "ci_lower", "ci_upper", "note"]
    rows: list[list[Any]] = []

    for c in rel["constructs"]:
        rows.append(
            [
                "reliability",
                c["label"],
                "cronbach_alpha",
                round(c["cronbach_alpha"], 4) if c["cronbach_alpha"] is not None else "",
                c["n"],
                "",
                "",
                "",
                c["interpretation_note"],
            ]
        )

    all_corrs = (
        corr["dimension_vs_satisfaction"]
        + [corr["overall_usability_vs_satisfaction"], corr["satisfaction_vs_continued_intention"]]
    )
    for item in all_corrs:
        rows.append(
            [
                "correlation_pearson",
                f"{item['variable_x']} vs {item['variable_y']}",
                "r",
                round(item["r"], 4) if item["r"] is not None else "",
                item["n"],
                round(item["p_value"], 6) if item["p_value"] is not None else "",
                round(item["ci_lower"], 4) if item["ci_lower"] is not None else "",
                round(item["ci_upper"], 4) if item["ci_upper"] is not None else "",
                item.get("note", ""),
            ]
        )

    for m in reg["models"]:
        if "error" in m:
            rows.append(["regression", m["model_id"], "status", "error", m["n"], "", "", "", m["error"]])
            continue
        rows.append(["regression", m["model_id"], "r_squared", round(m["r_squared"], 4), m["n"], "", "", "", m["title"]])
        rows.append(["regression", m["model_id"], "adjusted_r_squared", round(m["adjusted_r_squared"], 4), m["n"], "", "", "", ""])
        for term, coef in m["coefficients"].items():
            ci = m["confidence_intervals"][term]
            rows.append(
                [
                    "regression",
                    m["model_id"],
                    f"coef_{term}",
                    round(coef, 4) if coef is not None else "",
                    m["n"],
                    round(m["p_values"][term], 6) if m["p_values"][term] is not None else "",
                    round(ci["lower"], 4) if ci["lower"] is not None else "",
                    round(ci["upper"], 4) if ci["upper"] is not None else "",
                    f"SE={round(m['standard_errors'][term], 4)}" if m["standard_errors"][term] is not None else "",
                ]
            )

    for t in themes["themes"]:
        rows.append(
            [
                "thematic_summary",
                f"Q{t['question_id']} - {t['theme']}",
                "count",
                t["count"],
                t["total_responses_for_question"],
                "",
                "",
                "",
                f"pct_of_coded={t['percentage_of_coded_responses']}" if t["percentage_of_coded_responses"] is not None else "",
            ]
        )

    return _to_csv_string(headers, rows)
