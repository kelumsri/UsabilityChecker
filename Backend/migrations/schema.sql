-- UsabilityCheck SQLite Schema (v1.0)
-- Enable foreign keys on every connection: PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS app (
    app_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    category TEXT NOT NULL CHECK (category IN (
        'Banking / Finance',
        'Shopping / E-commerce',
        'Education / Learning',
        'Transport / Ride-hailing',
        'Food delivery',
        'Communication / Social media',
        'Other'
    )),
    description TEXT,
    logo_path TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS question (
    question_id INTEGER PRIMARY KEY,
    questionnaire_version TEXT NOT NULL DEFAULT '1.0',
    question_number INTEGER NOT NULL,
    section TEXT NOT NULL CHECK (section IN ('A', 'B', 'C', 'D', 'E')),
    dimension TEXT,
    text TEXT NOT NULL,
    question_type TEXT NOT NULL CHECK (question_type IN ('choice', 'likert', 'open')),
    options_json TEXT,
    is_required INTEGER NOT NULL DEFAULT 1 CHECK (is_required IN (0, 1)),
    display_order INTEGER NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE(questionnaire_version, question_number)
);

CREATE TABLE IF NOT EXISTS researcher (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    last_login_at TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS response (
    response_id INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id INTEGER NOT NULL REFERENCES app(app_id),
    questionnaire_version TEXT NOT NULL,
    age_group TEXT NOT NULL,
    app_category TEXT NOT NULL,
    app_name_other TEXT,
    usage_duration TEXT NOT NULL,
    usage_frequency TEXT NOT NULL,
    consent_given INTEGER NOT NULL CHECK (consent_given = 1),
    idempotency_key TEXT UNIQUE,
    submitted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS answer (
    answer_id INTEGER PRIMARY KEY AUTOINCREMENT,
    response_id INTEGER NOT NULL REFERENCES response(response_id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES question(question_id),
    value INTEGER NOT NULL CHECK (value BETWEEN 1 AND 5),
    UNIQUE(response_id, question_id)
);

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
    response_id INTEGER NOT NULL REFERENCES response(response_id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES question(question_id),
    text TEXT NOT NULL,
    theme TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(response_id, question_id)
);

CREATE TABLE IF NOT EXISTS analysis_run (
    analysis_id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_type TEXT NOT NULL,
    filters_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    questionnaire_version TEXT NOT NULL,
    generated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    generated_by INTEGER REFERENCES researcher(user_id),
    method_version TEXT NOT NULL DEFAULT '1.0'
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    researcher_id INTEGER REFERENCES researcher(user_id),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    details TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_response_app_date ON response(app_id, submitted_at);
CREATE INDEX IF NOT EXISTS idx_response_version ON response(questionnaire_version);
CREATE INDEX IF NOT EXISTS idx_answer_question_response ON answer(question_id, response_id);
CREATE INDEX IF NOT EXISTS idx_feedback_question_response ON feedback(question_id, response_id);
CREATE INDEX IF NOT EXISTS idx_question_version_order ON question(questionnaire_version, display_order);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON audit_log(created_at);
