#!/usr/bin/env python3
"""
Incremental SQLite database migration script.

Compares source (local) database to target (production) database and applies:
1. Schema changes: CREATE TABLE, ALTER TABLE ADD COLUMN, CREATE INDEX
2. Data changes: INSERT missing rows (by primary key), UPDATE changed rows

Usage:
    python scripts/migrate_db.py --source ./resumer.db --target /app/data/resumer.db
    python scripts/migrate_db.py --source ./resumer.db --target /app/data/resumer.db --dry-run
"""

import argparse
import logging
import sqlite3
import sys
from dataclasses import dataclass
from typing import Any

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)


@dataclass
class Column:
    name: str
    type: str
    notnull: int
    default_value: Any
    pk: int


@dataclass
class TableSchema:
    name: str
    columns: dict[str, Column]
    indexes: list[dict]
    foreign_keys: list[dict]


def get_table_schema(conn: sqlite3.Connection, table_name: str) -> TableSchema:
    """Extract complete schema for a table."""
    # Columns
    cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    columns = {
        c[1]: Column(name=c[1], type=c[2], notnull=c[3], default_value=c[4], pk=c[5])
        for c in cols
    }

    # Indexes
    indexes = conn.execute(f"PRAGMA index_list({table_name})").fetchall()
    index_details = []
    for idx in indexes:
        idx_name = idx[1]
        idx_info = conn.execute(f"PRAGMA index_info({idx_name})").fetchall()
        index_details.append({"name": idx_name, "unique": bool(idx[2]), "columns": [i[2] for i in idx_info]})

    # Foreign keys
    fks = conn.execute(f"PRAGMA foreign_key_list({table_name})").fetchall()
    fk_details = [{"id": f[0], "seq": f[1], "table": f[2], "from": f[3], "to": f[4], "on_update": f[5], "on_delete": f[6], "match": f[7]} for f in fks]

    return TableSchema(name=table_name, columns=columns, indexes=index_details, foreign_keys=fk_details)


def get_all_tables(conn: sqlite3.Connection) -> list[str]:
    """Get all user table names (exclude sqlite_* and internal)."""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
    return [r[0] for r in rows]


def compare_schemas(source: TableSchema, target: TableSchema) -> list[str]:
    """Generate DDL statements to make target match source."""
    statements = []

    # Missing columns
    for col_name, col in source.columns.items():
        if col_name not in target.columns:
            # Build column definition
            col_def = f"{col_name} {col.type}"
            if col.notnull:
                col_def += " NOT NULL"
            if col.default_value is not None:
                col_def += f" DEFAULT {col.default_value}"
            if col.pk:
                col_def += " PRIMARY KEY"
            statements.append(f"ALTER TABLE {source.name} ADD COLUMN {col_def};")
            log.info(f"  + Column: {source.name}.{col_name} ({col.type})")

    # Missing indexes (simplified - only unique indexes for now)
    target_idx_cols = {tuple(sorted(i["columns"])): i for i in target.indexes}
    for idx in source.indexes:
        if idx["unique"]:
            key = tuple(sorted(idx["columns"]))
            if key not in target_idx_cols:
                col_list = ", ".join(idx["columns"])
                statements.append(f"CREATE UNIQUE INDEX IF NOT EXISTS {idx['name']} ON {source.name}({col_list});")
                log.info(f"  + Index: {idx['name']} ON {source.name}({col_list})")

    return statements


def get_primary_keys(conn: sqlite3.Connection, table_name: str) -> list[str]:
    """Get primary key column names for a table."""
    cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return [c[1] for c in cols if c[5] > 0]


def migrate_table_data(source_conn: sqlite3.Connection, target_conn: sqlite3.Connection, table_name: str, dry_run: bool = False) -> tuple[int, int]:
    """Migrate data for a single table. Returns (inserted, updated)."""
    pk_cols = get_primary_keys(source_conn, table_name)
    if not pk_cols:
        log.warning(f"  Table {table_name} has no primary key, skipping data migration")
        return 0, 0

    # Get all columns (exclude auto PK for insert)
    source_cols = [c[1] for c in source_conn.execute(f"PRAGMA table_info({table_name})").fetchall()]
    target_cols = [c[1] for c in target_conn.execute(f"PRAGMA table_info({table_name})").fetchall()]

    # Use intersection of columns (in case target has fewer)
    common_cols = [c for c in source_cols if c in target_cols]

    if not common_cols:
        log.warning(f"  No common columns for {table_name}, skipping")
        return 0, 0

    col_list = ", ".join(common_cols)
    placeholders = ", ".join(["?" for _ in common_cols])
    pk_placeholders = " AND ".join([f"{c} = ?" for c in pk_cols])

    # Fetch all source rows
    source_rows = source_conn.execute(f"SELECT {col_list} FROM {table_name}").fetchall()
    if not source_rows:
        log.info(f"  No rows in source {table_name}")
        return 0, 0

    inserted = 0
    updated = 0

    for row in source_rows:
        row_dict = dict(zip(common_cols, row))
        pk_values = tuple(row_dict[c] for c in pk_cols)

        # Check if row exists in target
        existing = target_conn.execute(
            f"SELECT {col_list} FROM {table_name} WHERE {pk_placeholders}", pk_values
        ).fetchone()

        if existing:
            # Check if data differs (simple comparison)
            existing_dict = dict(zip(common_cols, existing))
            if existing_dict != row_dict:
                # Update
                set_clause = ", ".join([f"{c} = ?" for c in common_cols if c not in pk_cols])
                if set_clause:
                    update_values = tuple(row_dict[c] for c in common_cols if c not in pk_cols) + pk_values
                    if not dry_run:
                        target_conn.execute(
                            f"UPDATE {table_name} SET {set_clause} WHERE {pk_placeholders}", update_values
                        )
                    updated += 1
                    log.debug(f"  ~ Update {table_name} PK={pk_values}")
        else:
            # Insert
            if not dry_run:
                target_conn.execute(f"INSERT INTO {table_name} ({col_list}) VALUES ({placeholders})", row)
            inserted += 1
            log.debug(f"  + Insert {table_name} PK={pk_values}")

    return inserted, updated


def migrate_database(source_path: str, target_path: str, dry_run: bool = False) -> bool:
    """Main migration function."""
    log.info(f"Source: {source_path}")
    log.info(f"Target: {target_path}")
    log.info(f"Dry run: {dry_run}")

    source_conn = sqlite3.connect(source_path)
    target_conn = sqlite3.connect(target_path)

    try:
        # Enable foreign keys
        source_conn.execute("PRAGMA foreign_keys = ON")
        target_conn.execute("PRAGMA foreign_keys = ON")

        source_tables = get_all_tables(source_conn)
        target_tables = get_all_tables(target_conn)

        log.info(f"Source tables: {source_tables}")
        log.info(f"Target tables: {target_tables}")

        # 1. Create missing tables
        for table in source_tables:
            if table not in target_tables:
                # Get CREATE TABLE statement from source
                create_sql = source_conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()
                if create_sql and create_sql[0]:
                    log.info(f"Creating table: {table}")
                    if not dry_run:
                        target_conn.execute(create_sql[0])
                    target_tables.append(table)

        # 2. Migrate schema for each table
        total_ddl = 0
        for table in source_tables:
            if table not in target_tables:
                continue

            source_schema = get_table_schema(source_conn, table)
            target_schema = get_table_schema(target_conn, table)

            ddl_statements = compare_schemas(source_schema, target_schema)
            if ddl_statements:
                log.info(f"Schema changes for {table}:")
                for stmt in ddl_statements:
                    if not dry_run:
                        try:
                            target_conn.execute(stmt)
                        except sqlite3.Error as e:
                            log.warning(f"  DDL failed: {e}")
                    total_ddl += 1

        if not dry_run:
            target_conn.commit()
        log.info(f"Applied {total_ddl} DDL statements")

        # 3. Migrate data for each table (in dependency order)
        # Order matters for FK - parents before children
        migration_order = [
            "users",
            "skills",
            "skill_bullets",
            "skill_versions",
            "skill_version_bullets",
            "experiences",
            "experience_bullets",
            "projects",
            "project_bullets",
            "project_versions",
            "project_version_bullets",
            "education",
            "user_references",
            "summaries",
        ]

        # Add any tables not in the order
        for table in source_tables:
            if table not in migration_order:
                migration_order.append(table)

        total_inserted = 0
        total_updated = 0

        for table in migration_order:
            if table not in source_tables or table not in target_tables:
                continue

            log.info(f"Migrating data: {table}")
            inserted, updated = migrate_table_data(source_conn, target_conn, table, dry_run)
            if inserted or updated:
                log.info(f"  {inserted} inserted, {updated} updated")
            total_inserted += inserted
            total_updated += updated

        if not dry_run:
            target_conn.commit()

        log.info(f"Done. Total: {total_inserted} inserted, {total_updated} updated")
        return True

    except Exception as e:
        log.error(f"Migration failed: {e}")
        if not dry_run:
            target_conn.rollback()
        return False
    finally:
        source_conn.close()
        target_conn.close()


def main():
    parser = argparse.ArgumentParser(description="Incremental SQLite database migration")
    parser.add_argument("--source", required=True, help="Source database path (local)")
    parser.add_argument("--target", required=True, help="Target database path (production)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without applying")
    args = parser.parse_args()

    import os
    if not os.path.exists(args.source):
        log.error(f"Source database not found: {args.source}")
        sys.exit(1)
    if not os.path.exists(args.target):
        log.error(f"Target database not found: {args.target}")
        sys.exit(1)

    success = migrate_database(args.source, args.target, args.dry_run)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()