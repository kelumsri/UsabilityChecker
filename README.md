# UsabilityCheck — Mobile App Usability Evaluation & Research Analytics System

**UsabilityCheck** is a responsive Flask + SQLite + Chart.js web application built according to the approved Kingston University London (ESOFT Metro Campus) BSc Research Project Proposal and Software Requirements Specification (SRS v1.0, 24 December 2026).

It supports:
- **Public anonymous mobile app usability evaluations** (informed consent + 18+ eligibility check, 22-item questionnaire across 5 sections, Likert 1–5 scales, optional open-ended feedback, idempotent transactional submission).
- **Researcher portal** (secure scrypt authentication, CSRF protection, rate limiting, app catalogue CRUD with safe logo uploads, paginated responses & manual thematic coding of Q20–Q22, interactive Chart.js dashboard with radar/bar/comparison charts, neutral low-score flags).
- **Statistical analysis workbench** (descriptive statistics, Cronbach’s α for multi-item constructs Satisfaction Q13–Q16 & Continued Usage Intention Q17–Q19, Pearson & Spearman correlations with 95% Fisher-z CIs, OLS linear regressions for H1, RQ4, and H2 with VIF and diagnostics, and thematic summaries).
- **CSV exports** (`responses.csv`, `summary.csv`, `analysis.csv`) with active filter parity and spreadsheet formula-injection sanitization.
- **SQLite online backup & restore** with integrity verification.

---

## Development Roadmap Status

| Phase | Description | Status |
|-------|-------------|--------|
| Phase 0 | Requirements freeze & open-decision baseline ([PHASE0_DECISIONS.md](docs/PHASE0_DECISIONS.md)) | Implemented (sign-off checklist ready) |
| Phase 1 | Backend foundation, SQLite schema, question seed, health & error handling | Completed |
| Phase 2 | Core public APIs, consent/validation, transactional submit, auth & app CRUD | Completed |
| Phase 3 | Scoring engine, aggregates, dashboard APIs, low-score flags & feedback coding | Completed |
| Phase 4 | Descriptive stats, Cronbach’s α, correlations, OLS regressions & CSV exports | Completed |
| Phase 5 | Responsive public survey UI & researcher portal with Chart.js | Completed |
| Phase 6 | Automated unit, integration, security, scoring-accuracy & backup/restore tests | Completed |
| Phase 7 | Deployment & handover configuration (`wsgi.py`, `.env.example`, backup guide) | Ready for hosting |

---

## Project Structure

```
UsabilityChecker/
├── Frontend/
│   ├── templates/            # Public & researcher portal Jinja2 templates
│   │   ├── base.html
│   │   ├── public/
│   │   └── admin/
│   └── static/               # CSS design system & vanilla JS API/survey client
│       ├── css/
│       └── js/
├── Backend/
│   ├── app/
│   │   ├── __init__.py       # Application factory (wires Frontend/ templates & static)
│   │   ├── config.py         # Environment-based configuration
│   │   ├── db.py             # SQLite connections (PRAGMA foreign_keys = ON), schema init
│   │   ├── extensions.py     # APIError & sliding-window rate limiters
│   │   ├── security.py       # scrypt hashing, session timeout, CSRF, magic-byte logo check
│   │   ├── cli.py            # init-db, create-admin, seed-demo, backup-db, restore-db
│   │   ├── schemas/validators.py # Request parsing, pagination, date & app validation
│   │   ├── routes/
│   │   │   ├── public.py         # API-001..API-006 + safe logo serving
│   │   │   ├── auth.py           # API-007..API-010
│   │   │   ├── admin_apps.py     # API-011..API-017
│   │   │   ├── admin_responses.py# API-018..API-023
│   │   │   ├── analytics.py      # API-024..API-033
│   │   │   ├── exports.py        # API-034..API-036
│   │   │   └── pages.py          # HTML page routes
│   │   └── services/
│   │       ├── scoring.py        # Pure deterministic scoring (ST-01..ST-03)
│   │       ├── statistics.py     # Descriptive, alpha, correlation, OLS, thematic summary
│   │       ├── survey.py         # Questionnaire loader & atomic transactional submit
│   │       ├── export_service.py # Formula-safe CSV exports
│   │       ├── audit.py          # Operational audit log (no respondent PII)
│   │       └── backup.py         # Online SQLite backup & integrity-checked restore
│   ├── migrations/
│   │   ├── schema.sql        # Relational SQLite schema with CHECK/UNIQUE constraints
│   │   └── seed_questions.py # Approved 22-item questionnaire v1.0
│   ├── tests/                # Automated pytest suite
│   ├── requirements.txt
│   ├── run.py                # Local development server
│   └── wsgi.py               # Production WSGI entrypoint (Gunicorn)
├── docs/
│   └── PHASE0_DECISIONS.md   # Open decisions (D-01..D-08) & ethics baseline
├── instance/                 # Local SQLite DB, uploads & backups (git-ignored)
├── pytest.ini
└── .env.example
```

---

## Quick Start (Local Development — Windows PowerShell)

```powershell
# 1. Create and activate virtual environment (already created if you used setup)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r Backend\requirements.txt

# 3. Copy environment template and set a strong SECRET_KEY
Copy-Item .env.example .env

# 4. Initialize database & seed questionnaire v1.0
$env:FLASK_APP = "Backend/run.py"
flask init-db

# 5. Create your researcher account (no public registration)
flask create-admin

# 6. (Optional — for testing UI only; DO NOT mix with live research data!)
flask seed-demo --count 40

# 7. Run the development server
python Backend\run.py
```

Open:
- **Public Home:** http://127.0.0.1:5000/
- **Public Evaluation Survey:** http://127.0.0.1:5000/evaluate
- **Researcher Login:** http://127.0.0.1:5000/researcher/login

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Database Backup & Restore

```powershell
# Create a consistent online SQLite backup in BACKUP_FOLDER
$env:FLASK_APP = "Backend/run.py"
flask backup-db

# Restore (runs PRAGMA integrity_check before overwriting the target DB)
flask restore-db "instance\backups\usabilitycheck_backup_YYYYMMDDTHHMMSSZ.db"
```

> **Important:** Never commit `instance/`, `.env`, uploaded logos, database files, or raw CSV exports to Git. They are excluded in `.gitignore`.

---

## Key REST API Endpoints (`/api/v1`)

- **Public:** `GET /health`, `GET /public/config`, `GET /apps`, `GET /apps/<id>`, `GET /questionnaire`, `POST /responses`
- **Auth:** `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/change-password`
- **Admin Apps:** `GET/POST /admin/apps`, `GET/PUT /admin/apps/<id>`, `PATCH /admin/apps/<id>/status`, `POST/DELETE /admin/apps/<id>/logo`
- **Responses & Feedback:** `GET /admin/responses`, `GET /admin/responses/<id>`, `GET /admin/apps/<id>/responses/summary`, `GET /admin/feedback`, `PATCH /admin/feedback/<id>/theme`, `GET /admin/questions`
- **Analytics & Statistics:** `GET /admin/analytics/overview`, `GET /admin/analytics/apps/<id>`, `GET /admin/analytics/compare`, `GET /admin/analytics/low-dimensions`, `POST /admin/analysis/descriptive`, `POST /admin/analysis/reliability`, `POST /admin/analysis/correlation`, `POST /admin/analysis/regression`, `GET /admin/analysis/runs/<id>`, `GET /admin/analysis/feedback-themes`
- **Exports:** `GET /admin/exports/responses.csv`, `GET /admin/exports/summary.csv`, `GET /admin/exports/analysis.csv`

All cookie-authenticated mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) require the `X-CSRF-Token` header returned on login and `/auth/me`.

---

## Production Deployment Checklist

1. Set `FLASK_ENV=production`, a strong random `SECRET_KEY`, and `SESSION_COOKIE_SECURE=true` (behind HTTPS).
2. Serve via Gunicorn on Linux hosts (e.g. Render / PythonAnywhere): `gunicorn --chdir Backend wsgi:app`.
3. Store the SQLite database file, uploaded logos, and backups outside public static paths on persistent storage.
4. Create the initial researcher account using `flask create-admin` (never use demo seed data for live research).
5. Confirm all open decisions in [docs/PHASE0_DECISIONS.md](docs/PHASE0_DECISIONS.md) and obtain institutional ethics approval before live data collection.
