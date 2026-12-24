"""Approved questionnaire v1.0 constants and seed data from Proposal Appendix A & SRS Section 7."""

from __future__ import annotations

import json
import sqlite3

QUESTIONNAIRE_VERSION = "1.0"

AGE_GROUPS = [
    "18-24",
    "25-34",
    "35-44",
    "45-54",
    "55 and above",
]

APP_CATEGORIES = [
    "Banking / Finance",
    "Shopping / E-commerce",
    "Education / Learning",
    "Transport / Ride-hailing",
    "Food delivery",
    "Communication / Social media",
    "Other",
]

USAGE_DURATIONS = [
    "Less than 1 month",
    "1-6 months",
    "6-12 months",
    "1-2 years",
    "More than 2 years",
]

USAGE_FREQUENCIES = [
    "Several times a day",
    "Daily",
    "Several times a week",
    "Weekly",
    "Monthly or less",
]

LIKERT_LABELS = {
    1: "Strongly Disagree",
    2: "Disagree",
    3: "Neutral",
    4: "Agree",
    5: "Strongly Agree",
}

USABILITY_DIMENSION_QUESTIONS = {
    6: ("learnability", "Learnability"),
    7: ("navigation", "Navigation"),
    8: ("findability", "Findability"),
    9: ("clarity", "Clarity"),
    10: ("efficiency", "Efficiency"),
    11: ("consistency", "Consistency"),
    12: ("error_recovery", "Error recovery"),
}

SATISFACTION_QUESTION_IDS = [13, 14, 15, 16]
CONTINUED_INTENTION_QUESTION_IDS = [17, 18, 19]
USABILITY_QUESTION_IDS = [6, 7, 8, 9, 10, 11, 12]
LIKERT_QUESTION_IDS = list(range(6, 20))
OPEN_FEEDBACK_QUESTION_IDS = [20, 21, 22]

SUGGESTED_THEMES = [
    "Navigation",
    "Login",
    "Payment",
    "Performance",
    "Accessibility",
    "Clarity / Labels",
    "Error Handling",
    "Features",
    "Design / UI",
    "Other",
]

QUESTIONS_V1 = [
    # Section A: Background and App Usage (Q1-Q5)
    (1, "1.0", 1, "A", None, "What is your age group?", "choice", AGE_GROUPS, 1, 1),
    (2, "1.0", 2, "A", None, "Which type of mobile application are you evaluating?", "choice", APP_CATEGORIES, 1, 2),
    (3, "1.0", 3, "A", None, "Which specific application are you evaluating?", "choice", None, 1, 3),
    (4, "1.0", 4, "A", None, "How long have you been using this application?", "choice", USAGE_DURATIONS, 1, 4),
    (5, "1.0", 5, "A", None, "How often do you use this application?", "choice", USAGE_FREQUENCIES, 1, 5),
    # Section B: Ease of Use and Navigation / Perceived Usability (Q6-Q12)
    (6, "1.0", 6, "B", "Learnability", "I can learn how to use this application easily.", "likert", None, 1, 6),
    (7, "1.0", 7, "B", "Navigation", "The menus and navigation are easy to understand.", "likert", None, 1, 7),
    (8, "1.0", 8, "B", "Findability", "I can find the features I need without difficulty.", "likert", None, 1, 8),
    (9, "1.0", 9, "B", "Clarity", "The labels, buttons and instructions are clear.", "likert", None, 1, 9),
    (10, "1.0", 10, "B", "Efficiency", "I can complete my usual tasks without unnecessary steps.", "likert", None, 1, 10),
    (11, "1.0", 11, "B", "Consistency", "The application behaves consistently when I use similar features.", "likert", None, 1, 11),
    (12, "1.0", 12, "B", "Error recovery", "When an error occurs, I can understand what went wrong and how to recover.", "likert", None, 1, 12),
    # Section C: User Satisfaction (Q13-Q16)
    (13, "1.0", 13, "C", "Satisfaction", "Overall, I am satisfied with this application's usability.", "likert", None, 1, 13),
    (14, "1.0", 14, "C", "Satisfaction", "This application meets my expectations for ease of use.", "likert", None, 1, 14),
    (15, "1.0", 15, "C", "Satisfaction", "Using this application is a positive experience.", "likert", None, 1, 15),
    (16, "1.0", 16, "C", "Satisfaction", "I am satisfied with how easily I can complete my usual tasks.", "likert", None, 1, 16),
    # Section D: Continued Usage Intention (Q17-Q19)
    (17, "1.0", 17, "D", "Continued usage intention", "I intend to continue using this application in the future.", "likert", None, 1, 17),
    (18, "1.0", 18, "D", "Continued usage intention", "I expect to use this application regularly in the future.", "likert", None, 1, 18),
    (19, "1.0", 19, "D", "Continued usage intention", "I would prefer to continue using this application rather than switch to an alternative, assuming it meets my needs.", "likert", None, 1, 19),
    # Section E: Open-Ended Feedback (Q20-Q22)
    (20, "1.0", 20, "E", None, "What is the biggest difficulty you experience when using this application?", "open", None, 1, 20),
    (21, "1.0", 21, "E", None, "Which feature or part of the application would you improve first?", "open", None, 1, 21),
    (22, "1.0", 22, "E", None, "Is there anything else you would like to tell the developers about your experience?", "open", None, 0, 22),
]


def seed_questions(conn: sqlite3.Connection, q20_q21_required: bool = True) -> int:
    """Idempotently seed questionnaire v1.0 items without overwriting live responses."""
    inserted = 0
    for item in QUESTIONS_V1:
        qid, version, qnum, section, dimension, text, qtype, options, is_req, order = item
        if qnum in (20, 21):
            is_req = 1 if q20_q21_required else 0
        options_json = json.dumps(options) if options is not None else None
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO question (
                question_id, questionnaire_version, question_number, section,
                dimension, text, question_type, options_json, is_required,
                display_order, is_active
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (qid, version, qnum, section, dimension, text, qtype, options_json, is_req, order),
        )
        inserted += cursor.rowcount
    return inserted
