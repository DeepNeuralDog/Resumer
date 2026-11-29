"""One-off import of legacy Turso data into the local SQLite database.

Turso is no longer a runtime dependency. Run this script with the old Turso
credentials still present in ``.env``:

    uv run --with turso-serverless python scripts/import_turso_to_sqlite.py

The importer preserves row IDs so existing frontend data keeps working. It
refuses to write into a database that already contains users unless
``--replace`` is passed. Use ``--target`` to import into a scratch file first.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")


# (table, source columns, target columns). Source columns use the legacy names
# that exist in the live Turso database; target columns are the canonical
# names created by app.database.init_database().
TABLES: list[tuple[str, list[str], list[str]]] = [
    (
        "users",
        [
            "id", "name", "email", "password_hash", "phone", "location",
            "linkedin", "github", "website", "profile_picture_base64", "created_at",
        ],
        [
            "id", "name", "email", "password_hash", "phone", "location",
            "linkedin", "github", "website", "profile_picture_base64", "created_at",
        ],
    ),
    ("summaries", ["id", "text", "user"], ["id", "text", "user_id"]),
    ("skills", ["id", "skill_name", "user"], ["id", "skill_name", "user_id"]),
    ("skill_bullets", ["id", "text", "skill"], ["id", "text", "skill_id"]),
    (
        "experiences",
        ["id", "experience_name", "start_year", "end_year", "ongoing", "user"],
        ["id", "experience_name", "start_year", "end_year", "ongoing", "user_id"],
    ),
    ("experience_bullets", ["id", "text", "experience"], ["id", "text", "experience_id"]),
    (
        "projects",
        ["id", "project_name", "github_link", "user"],
        ["id", "project_name", "github_link", "user_id"],
    ),
    ("project_bullets", ["id", "text", "project"], ["id", "text", "project_id"]),
    (
        "education",
        ["id", "education_name", "institution", "start", "end", "grade", "user"],
        ["id", "education_name", "institution", "start", "end", "grade", "user_id"],
    ),
    (
        "user_references",
        [
            "id", "referer_name", "referer_institute", "position",
            "connection_type", "institution_url", "user_id",
        ],
        [
            "id", "referer_name", "referer_institute", "position",
            "connection_type", "institution_url", "user_id",
        ],
    ),
    (
        "skill_versions",
        ["id", "skill_id", "version_name", "is_base", "job_description_summary", "created_at"],
        ["id", "skill_id", "version_name", "is_base", "job_description_summary", "created_at"],
    ),
    (
        "skill_version_bullets",
        ["id", "text", "skill_version_id"],
        ["id", "text", "skill_version_id"],
    ),
    (
        "project_versions",
        ["id", "project_id", "version_name", "is_base", "job_description_summary", "created_at"],
        ["id", "project_id", "version_name", "is_base", "job_description_summary", "created_at"],
    ),
    (
        "project_version_bullets",
        ["id", "text", "project_version_id"],
        ["id", "text", "project_version_id"],
    ),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        default=os.getenv("SQLITE_DB_PATH", "./resumer.db"),
        help="SQLite file to write (default: SQLITE_DB_PATH)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read Turso and print row counts without writing SQLite",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Allow writing into a SQLite file that already contains users",
    )
    return parser.parse_args()


def normalize(value):
    """Convert values that sqlite3 cannot bind directly."""
    if isinstance(value, (str, int, float, bytes, type(None))):
        return value
    if isinstance(value, bool):
        return int(value)
    return str(value)


def connect_turso():
    try:
        import turso_serverless
    except ImportError as exc:
        raise SystemExit(
            "turso-serverless is not installed. Run this script with:\n"
            "  uv run --with turso-serverless python scripts/import_turso_to_sqlite.py"
        ) from exc

    url = os.getenv("DB_URL")
    token = os.getenv("DB_TOKEN")
    if not url or not token:
        raise SystemExit("DB_URL and DB_TOKEN must be set in .env to import from Turso.")

    return turso_serverless.connect(url, auth_token=token)


def source_counts(source) -> dict[str, int]:
    counts = {}
    for table, _, _ in TABLES:
        try:
            counts[table] = source.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        except Exception as exc:
            print(f"  ! {table}: cannot read ({exc})")
            counts[table] = 0
    return counts


def main() -> int:
    args = parse_args()
    target = Path(args.target).expanduser().resolve()

    source = connect_turso()
    counts = source_counts(source)
    print(f"Turso source rows: {counts}")
    if args.dry_run:
        print("Dry run only; nothing written.")
        return 0

    if target.exists() and not args.replace:
        try:
            existing = sqlite3.connect(target)
            users = existing.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            existing.close()
        except sqlite3.Error:
            users = 0
        if users:
            raise SystemExit(
                f"{target} already contains {users} users. "
                "Use --target with a fresh path or pass --replace."
            )

    # Point the app's settings at the requested file before importing it.
    os.environ["SQLITE_DB_PATH"] = str(target)
    from app import database as db  # noqa: E402  (import after env override)

    db.init_database()
    print(f"SQLite target: {target}")

    destination = sqlite3.connect(target, timeout=5)
    destination.execute("PRAGMA foreign_keys = ON")

    try:
        for table, source_columns, target_columns in TABLES:
            try:
                cursor = source.execute(f"SELECT * FROM {table}")
                rows = cursor.fetchall()
                available = [col[0] for col in cursor.description]
            except Exception as exc:
                print(f"  ! {table}: skipped ({exc})")
                continue

            placeholders = ", ".join("?" for _ in target_columns)
            columns_sql = ", ".join(target_columns)
            insert_sql = (
                f"INSERT OR IGNORE INTO {table} ({columns_sql}) VALUES ({placeholders})"
            )

            inserted = 0
            for row in rows:
                record = dict(zip(available, row))
                values = tuple(normalize(record.get(column)) for column in source_columns)
                destination.execute(insert_sql, values)
                inserted += 1

            destination.commit()
            target_count = destination.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            status = "ok" if target_count >= counts.get(table, 0) else "CHECK"
            print(f"  {table}: source={counts.get(table, 0)} inserted={inserted} target={target_count} [{status}]")

        foreign_key_errors = destination.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            print(f"  ! foreign key violations: {foreign_key_errors[:10]}")
        else:
            print("  foreign key check: ok")
    finally:
        destination.close()
        try:
            source.close()
        except Exception:
            pass

    print("Import complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
