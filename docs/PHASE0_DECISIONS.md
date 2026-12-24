# Phase 0 — Requirements Freeze & Open Decisions Baseline

This document captures the baseline decisions implemented in **UsabilityCheck v1.0** from the approved Project Proposal and SRS (v1.0, 24 December 2026), along with items recommended for written sign-off with the client and academic supervisor before live data collection begins.

## 1. Confirmed Questionnaire Baseline (`questionnaire_version = "1.0"`)

- **Pre-survey (not counted as part of the 22 items):** Participant information statement, voluntary participation & anonymity notice, and required consent + 18+ eligibility checkbox.
- **Section A — Background and App Usage (Q1–Q5):**
  - Q1: Age group (`18-24`, `25-34`, `35-44`, `45-54`, `55 and above`).
  - Q2: Mobile app category (`Banking / Finance`, `Shopping / E-commerce`, `Education / Learning`, `Transport / Ride-hailing`, `Food delivery`, `Communication / Social media`, `Other`).
  - Q3: Specific application evaluated (active catalogue selection; optional free-text `app_name_other` when `ALLOW_FREE_TEXT_APP=true` — see D-01).
  - Q4: Usage duration (`Less than 1 month`, `1-6 months`, `6-12 months`, `1-2 years`, `More than 2 years`).
  - Q5: Usage frequency (`Several times a day`, `Daily`, `Several times a week`, `Weekly`, `Monthly or less`).
- **Section B — Perceived Usability (Q6–Q12, 5-point Likert):** Single-item dimensions:
  - Q6 Learnability, Q7 Navigation, Q8 Findability, Q9 Clarity, Q10 Efficiency, Q11 Consistency, Q12 Error recovery.
- **Section C — User Satisfaction (Q13–Q16, 5-point Likert):** 4-item construct.
- **Section D — Continued Usage Intention (Q17–Q19, 5-point Likert):** 3-item construct.
- **Section E — Open-Ended Feedback (Q20–Q22):** Q20 biggest difficulty, Q21 feature to improve first, Q22 optional additional comment.

Likert scale labels: `1 = Strongly Disagree`, `2 = Disagree`, `3 = Neutral`, `4 = Agree`, `5 = Strongly Agree`.

## 2. Scoring & Statistical Rules

- **Dimension scores (Q6–Q12):** Equal to the respondent's valid integer rating (`1`–`5`).
- **Overall usability index:** Arithmetic mean of the seven Q6–Q12 ratings (`(Q6+...+Q12)/7`).
- **Satisfaction score:** Arithmetic mean of Q13–Q16 (`(Q13+...+Q16)/4`).
- **Continued usage intention score:** Arithmetic mean of Q17–Q19 (`(Q17+...+Q19)/3`).
- **Display rounding:** 2 decimal places (`3.57`); full precision retained for statistical analysis.
- **Low-score flag threshold:** Default `3.00 / 5.00` (configurable via `LOW_SCORE_THRESHOLD`). Wording is neutral: *"Lower rating observed — review this area."* Never claims causation.
- **Reliability (Cronbach's α):** Computed **only** for multi-item constructs Satisfaction (Q13–Q16) and Continued Usage Intention (Q17–Q19). Single-item dimensions (Q6–Q12) are explicitly excluded from Cronbach's α per SRS §8.5.
- **Correlations:** Pearson `r` with `p`-value, `n`, and Fisher-z 95% confidence interval (plus optional Spearman `rho` sensitivity check).
- **Regressions:**
  - Model 1 (H1): Satisfaction ~ Overall Usability Index
  - Model 2 (RQ4): Satisfaction ~ Q6 + Q7 + Q8 + Q9 + Q10 + Q11 + Q12 (includes VIF multicollinearity diagnostics)
  - Model 3 (H2): Continued Usage Intention ~ Satisfaction

## 3. Open Decisions (D-01 to D-08) — Default Implementation Pending Supervisor Sign-off

| ID | Decision | Implemented Default | Config / Change Path |
|----|----------|---------------------|----------------------|
| D-01 | Q3 app selection (catalogue only vs. free text) | Active catalogue selection required; optional `app_name_other` allowed if enabled | `ALLOW_FREE_TEXT_APP=true` / `false` |
| D-02 | Questionnaire versioning | Stored on `question` & `response` tables; locked via `questionnaire_version` | `ACTIVE_QUESTIONNAIRE_VERSION=1.0` |
| D-03 | Q20 & Q21 required status | Q20 and Q21 required, Q22 optional (matches SRS §7.5 note) | `Q20_Q21_REQUIRED=true` / `false` |
| D-04 | Overall usability definition | Mean of Q6–Q12 (single composite) | `app/services/scoring.py` |
| D-05 | Statistical analysis scope | Full descriptive stats, Cronbach's α, Pearson/Spearman, OLS Models 1–3 with diagnostics, thematic summary, CSV exports | `app/services/statistics.py` |
| D-06 | Researcher account provisioning | CLI command `flask create-admin` (no public registration) | `app/cli.py` |
| D-07 | Deployment & hosting | Local dev first; production-ready env config, Gunicorn/WSGI entrypoint & guide | `README.md`, `wsgi.py` |
| D-08 | Retention & deletion policy | Anonymous records; no post-submit lookup/withdrawal token; documented SQLite backup/restore | `README.md`, `app/services/backup.py` |

## 4. Privacy & Ethics Commitments (PDPA No. 9 of 2022)

- No respondent names, emails, phone numbers, device IDs, or IP addresses are stored in the research database.
- Explicit informed consent and 18+ eligibility confirmation are enforced server-side (`consent_given = 1`).
- Researcher authentication is completely separate from respondent data (`researcher` table has no FK to `response`).
