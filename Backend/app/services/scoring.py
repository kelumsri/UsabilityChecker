"""Pure deterministic scoring engine for UsabilityCheck (SRS Section 8)."""

from __future__ import annotations

from typing import Any

from migrations.seed_questions import (
    CONTINUED_INTENTION_QUESTION_IDS,
    SATISFACTION_QUESTION_IDS,
    USABILITY_DIMENSION_QUESTIONS,
    USABILITY_QUESTION_IDS,
)


def _mean(values: list[float | int]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def round_display(value: float | None, decimals: int = 2) -> float | None:
    if value is None:
        return None
    return round(float(value), decimals)


def score_single_response(answers_by_question: dict[int, int]) -> dict[str, Any]:
    """Compute respondent-level scores from a mapping of {question_id: rating(1-5)}.

    Retains full precision in raw fields and returns rounded 2-decimal display values.
    Missing answers are never silently treated as zero.
    """
    dimensions: dict[str, dict[str, Any]] = {}
    usability_values: list[int] = []
    for qid in USABILITY_QUESTION_IDS:
        slug, label = USABILITY_DIMENSION_QUESTIONS[qid]
        val = answers_by_question.get(qid)
        if val is not None:
            usability_values.append(int(val))
        dimensions[slug] = {
            "question_id": qid,
            "label": label,
            "score": int(val) if val is not None else None,
        }

    sat_values = [int(answers_by_question[q]) for q in SATISFACTION_QUESTION_IDS if q in answers_by_question]
    ci_values = [
        int(answers_by_question[q]) for q in CONTINUED_INTENTION_QUESTION_IDS if q in answers_by_question
    ]

    overall_raw = _mean(usability_values) if len(usability_values) == len(USABILITY_QUESTION_IDS) else None
    sat_raw = _mean(sat_values) if len(sat_values) == len(SATISFACTION_QUESTION_IDS) else None
    ci_raw = _mean(ci_values) if len(ci_values) == len(CONTINUED_INTENTION_QUESTION_IDS) else None

    return {
        "dimensions": dimensions,
        "overall_usability_raw": overall_raw,
        "overall_usability": round_display(overall_raw),
        "satisfaction_raw": sat_raw,
        "satisfaction": round_display(sat_raw),
        "continued_intention_raw": ci_raw,
        "continued_intention": round_display(ci_raw),
    }


def aggregate_scores(
    responses_answers: list[dict[int, int]],
    low_score_threshold: float = 3.0,
) -> dict[str, Any]:
    """Aggregate scores across multiple responses with valid denominators (n) per metric.

    Matches SRS §8.2, §8.3 and §8.4:
    - Never treats missing answers as zero.
    - Reports valid n for every score.
    - Flags dimensions strictly below low_score_threshold with neutral wording.
    """
    dim_buckets: dict[int, list[int]] = {qid: [] for qid in USABILITY_QUESTION_IDS}
    overall_respondent_means: list[float] = []
    overall_item_values: list[int] = []
    sat_respondent_means: list[float] = []
    ci_respondent_means: list[float] = []

    for ans_map in responses_answers:
        for qid in USABILITY_QUESTION_IDS:
            if qid in ans_map:
                dim_buckets[qid].append(int(ans_map[qid]))

        scored = score_single_response(ans_map)
        if scored["overall_usability_raw"] is not None:
            overall_respondent_means.append(scored["overall_usability_raw"])
            overall_item_values.extend(int(ans_map[q]) for q in USABILITY_QUESTION_IDS)
        if scored["satisfaction_raw"] is not None:
            sat_respondent_means.append(scored["satisfaction_raw"])
        if scored["continued_intention_raw"] is not None:
            ci_respondent_means.append(scored["continued_intention_raw"])

    dimension_summary: dict[str, dict[str, Any]] = {}
    low_dimensions: list[dict[str, Any]] = []

    for qid in USABILITY_QUESTION_IDS:
        slug, label = USABILITY_DIMENSION_QUESTIONS[qid]
        vals = dim_buckets[qid]
        mean_raw = _mean(vals)
        is_low = mean_raw is not None and mean_raw < low_score_threshold
        entry = {
            "question_id": qid,
            "key": slug,
            "label": label,
            "mean": round_display(mean_raw),
            "mean_raw": mean_raw,
            "n": len(vals),
            "below_threshold": is_low,
            "threshold": low_score_threshold,
            "note": "Lower rating observed — review this area." if is_low else None,
        }
        dimension_summary[slug] = entry
        if is_low:
            low_dimensions.append(
                {
                    "dimension": label,
                    "key": slug,
                    "question_id": qid,
                    "mean": round_display(mean_raw),
                    "n": len(vals),
                    "threshold": low_score_threshold,
                    "message": "Lower rating observed — review this area.",
                }
            )

    low_dimensions.sort(key=lambda item: item["mean"] if item["mean"] is not None else 999.0)

    overall_mean_raw = _mean(overall_respondent_means)
    overall_item_mean_raw = _mean(overall_item_values)
    sat_mean_raw = _mean(sat_respondent_means)
    ci_mean_raw = _mean(ci_respondent_means)

    return {
        "response_count": len(responses_answers),
        "threshold": low_score_threshold,
        "overall_usability": {
            "mean": round_display(overall_mean_raw),
            "mean_raw": overall_mean_raw,
            "item_level_mean": round_display(overall_item_mean_raw),
            "n": len(overall_respondent_means),
        },
        "satisfaction": {
            "mean": round_display(sat_mean_raw),
            "mean_raw": sat_mean_raw,
            "n": len(sat_respondent_means),
        },
        "continued_usage_intention": {
            "mean": round_display(ci_mean_raw),
            "mean_raw": ci_mean_raw,
            "n": len(ci_respondent_means),
        },
        "dimensions": dimension_summary,
        "low_dimensions": low_dimensions,
    }
