"""Flask CLI commands for DB initialization, admin creation, demo seeding, and backups."""

from __future__ import annotations

import random
import sqlite3
from datetime import datetime, timedelta, timezone

import click
from flask import Flask, current_app

from app.db import connect_sqlite, init_db
from app.security import hash_password
from app.services.backup import create_backup, restore_backup
from migrations.seed_questions import (
    AGE_GROUPS,
    APP_CATEGORIES,
    QUESTIONNAIRE_VERSION,
    USAGE_DURATIONS,
    USAGE_FREQUENCIES,
)


def register_cli(app: Flask) -> None:
    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Create database tables, indexes, and seed questionnaire v1.0."""
        init_db(current_app)
        click.echo(f"Initialized database at {current_app.config['DATABASE_PATH']}")

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True, help="Researcher username.")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Researcher password (minimum 8 characters).",
    )
    def create_admin_command(username: str, password: str) -> None:
        """Create a researcher/administrator account (D-06: no public registration)."""
        username = username.strip()
        if not username:
            raise click.BadParameter("Username cannot be empty.")
        if len(password) < 8:
            raise click.BadParameter("Password must be at least 8 characters long.")

        init_db(current_app)
        conn = connect_sqlite(current_app.config["DATABASE_PATH"])
        try:
            pw_hash = hash_password(password)
            conn.execute(
                "INSERT INTO researcher (username, password_hash, is_active) VALUES (?, ?, 1)",
                (username, pw_hash),
            )
            conn.commit()
            click.echo(f"Created researcher account '{username}'.")
        except sqlite3.IntegrityError:
            raise click.ClickException(f"Researcher username '{username}' already exists.")
        finally:
            conn.close()

    @app.cli.command("seed-demo")
    @click.option("--count", default=40, show_default=True, help="Synthetic responses to generate.")
    def seed_demo_command(count: int) -> None:
        """Seed sample apps and SYNTHETIC test responses (never mix with live research data!)."""
        init_db(current_app)
        conn = connect_sqlite(current_app.config["DATABASE_PATH"])
        try:
            demo_apps = [
                ("PickMe (Demo)", "Transport / Ride-hailing", "Local ride-hailing and delivery app (synthetic demo entry)."),
                ("ComBank Digital (Demo)", "Banking / Finance", "Mobile banking application (synthetic demo entry)."),
                ("Daraz (Demo)", "Shopping / E-commerce", "Online shopping marketplace (synthetic demo entry)."),
                ("Uber Eats (Demo)", "Food delivery", "Food ordering and delivery platform (synthetic demo entry)."),
                ("WhatsApp (Demo)", "Communication / Social media", "Instant messaging and voice calling app (synthetic demo entry)."),
            ]
            app_ids: list[tuple[int, str, list[float]]] = []
            profiles = {
                "PickMe (Demo)": [3.9, 3.2, 2.8, 3.6, 3.5, 3.4, 2.6],
                "ComBank Digital (Demo)": [3.2, 2.9, 2.7, 3.1, 2.8, 3.3, 2.5],
                "Daraz (Demo)": [4.1, 3.6, 3.5, 3.8, 3.7, 3.6, 3.2],
                "Uber Eats (Demo)": [4.4, 4.2, 4.1, 4.3, 4.2, 4.1, 3.8],
                "WhatsApp (Demo)": [4.7, 4.5, 4.4, 4.6, 4.6, 4.5, 4.0],
            }
            for name, category, desc in demo_apps:
                conn.execute(
                    "INSERT OR IGNORE INTO app (name, category, description, is_active) VALUES (?, ?, ?, 1)",
                    (name, category, desc),
                )
                row = conn.execute("SELECT app_id FROM app WHERE name = ?", (name,)).fetchone()
                app_ids.append((int(row["app_id"]), category, profiles[name]))

            rng = random.Random(2026)
            difficulties = [
                ("Finding the order/trip history takes too many taps.", "Navigation"),
                ("Error messages after failed payments do not explain what to do next.", "Error Handling"),
                ("Session logs out unexpectedly while completing a task.", "Login"),
                ("Buttons on smaller phone screens feel cluttered and hard to read.", "Design / UI"),
                ("Loading times are slow during peak hours.", "Performance"),
            ]
            improvements = [
                ("Simplify the bottom navigation bar.", "Navigation"),
                ("Make payment failure recovery clearer.", "Payment"),
                ("Keep font labels larger and more consistent.", "Clarity / Labels"),
                ("Add better search and filtering inside the main menu.", "Features"),
                ("Improve accessibility contrast on secondary actions.", "Accessibility"),
            ]
            now = datetime.now(timezone.utc)

            for i in range(count):
                app_id, category, means = rng.choice(app_ids)
                submitted_at = (now - timedelta(days=rng.randint(0, 21), hours=rng.randint(0, 23))).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )
                cursor = conn.execute(
                    """
                    INSERT INTO response (
                        app_id, questionnaire_version, age_group, app_category,
                        usage_duration, usage_frequency, consent_given, submitted_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        app_id,
                        QUESTIONNAIRE_VERSION,
                        rng.choice(AGE_GROUPS),
                        category if category in APP_CATEGORIES else "Other",
                        rng.choice(USAGE_DURATIONS),
                        rng.choice(USAGE_FREQUENCIES),
                        submitted_at,
                    ),
                )
                rid = int(cursor.lastrowid)

                # Generate correlated Likert ratings so demo analytics show realistic patterns.
                latent_shift = rng.gauss(0, 0.55)
                u_scores: list[int] = []
                for idx, base in enumerate(means):
                    val = int(round(min(5.0, max(1.0, rng.gauss(base + latent_shift, 0.65)))))
                    u_scores.append(val)
                    conn.execute(
                        "INSERT INTO answer (response_id, question_id, value) VALUES (?, ?, ?)",
                        (rid, 6 + idx, val),
                    )
                u_mean = sum(u_scores) / len(u_scores)
                sat_scores: list[int] = []
                for qid in (13, 14, 15, 16):
                    val = int(round(min(5.0, max(1.0, rng.gauss(u_mean + 0.1, 0.55)))))
                    sat_scores.append(val)
                    conn.execute(
                        "INSERT INTO answer (response_id, question_id, value) VALUES (?, ?, ?)",
                        (rid, qid, val),
                    )
                sat_mean = sum(sat_scores) / len(sat_scores)
                for qid in (17, 18, 19):
                    val = int(round(min(5.0, max(1.0, rng.gauss(sat_mean + 0.15, 0.55)))))
                    conn.execute(
                        "INSERT INTO answer (response_id, question_id, value) VALUES (?, ?, ?)",
                        (rid, qid, val),
                    )

                d_text, d_theme = rng.choice(difficulties)
                im_text, im_theme = rng.choice(improvements)
                conn.execute(
                    "INSERT INTO feedback (response_id, question_id, text, theme) VALUES (?, 20, ?, ?)",
                    (rid, d_text, d_theme if i % 3 != 0 else None),
                )
                conn.execute(
                    "INSERT INTO feedback (response_id, question_id, text, theme) VALUES (?, 21, ?, ?)",
                    (rid, im_text, im_theme if i % 4 != 0 else None),
                )
                if i % 2 == 0:
                    conn.execute(
                        "INSERT INTO feedback (response_id, question_id, text) VALUES (?, 22, ?)",
                        (rid, "Synthetic demo response for testing charts and thematic coding."),
                    )

            conn.commit()
            click.echo(f"Seeded {len(demo_apps)} demo apps and {count} synthetic test responses.")
        finally:
            conn.close()

    @app.cli.command("backup-db")
    def backup_db_command() -> None:
        """Create a consistent SQLite backup in BACKUP_FOLDER."""
        path = create_backup(current_app.config["DATABASE_PATH"], current_app.config["BACKUP_FOLDER"])
        click.echo(f"Backup created: {path}")

    @app.cli.command("restore-db")
    @click.argument("backup_file", type=click.Path(exists=True, dir_okay=False))
    def restore_db_command(backup_file: str) -> None:
        """Verify integrity and restore SQLite database from a backup file."""
        path = restore_backup(backup_file, current_app.config["DATABASE_PATH"])
        click.echo(f"Database restored from {backup_file} -> {path}")
