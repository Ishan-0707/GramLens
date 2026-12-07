"""Verify PostgreSQL catalog parity against GramLens SQLAlchemy ORM metadata.

Separates verified PostgreSQL extension-owned objects (via pg_depend deptype = 'e',
such as PostGIS spatial_ref_sys, topology, and tiger geocoder objects exposed on
the default search_path) from GramLens application tables, constraints, and indexes.
Exits non-zero if any application-schema drift, invalid index, or unmigrated head exists.
"""
# ruff: noqa: E402

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.models  # noqa: F401
from app.core.config import get_settings
from app.db.base import Base


def verify_application_schema_parity(database_url: str) -> dict[str, Any]:
    """Verify single Alembic head, current revision, index validity, and zero app drift."""
    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    script_dir = ScriptDirectory.from_config(alembic_cfg)
    heads = script_dir.get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Expected exactly 1 Alembic head, found {len(heads)}: {heads}")
    expected_head = heads[0]

    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            migration_ctx = MigrationContext.configure(
                connection,
                opts={"compare_type": True},
            )
            current_rev = migration_ctx.get_current_revision()
            if current_rev != expected_head:
                raise RuntimeError(
                    f"Database revision '{current_rev}' does not match Alembic head "
                    f"'{expected_head}'."
                )

            ext_table_rows = connection.execute(
                text(
                    """
                    SELECT DISTINCT n.nspname, c.relname, e.extname
                    FROM pg_depend d
                    JOIN pg_extension e ON e.oid = d.refobjid
                    JOIN pg_class c ON c.oid = d.objid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE d.deptype = 'e' AND c.relkind IN ('r', 'p', 'v', 'm')
                    ORDER BY e.extname, n.nspname, c.relname
                    """
                )
            ).fetchall()
            extension_tables = {(row[0], row[1]): row[2] for row in ext_table_rows}
            extension_table_names = {row[1] for row in ext_table_rows}

            ext_index_rows = connection.execute(
                text(
                    """
                    SELECT DISTINCT n.nspname, idx.relname, e.extname
                    FROM pg_depend d
                    JOIN pg_extension e ON e.oid = d.refobjid
                    JOIN pg_class idx ON idx.oid = d.objid
                    JOIN pg_namespace n ON n.oid = idx.relnamespace
                    WHERE d.deptype = 'e' AND idx.relkind = 'i'
                    """
                )
            ).fetchall()
            extension_index_names = {row[1] for row in ext_index_rows}

            invalid_indexes = connection.execute(
                text(
                    """
                    SELECT n.nspname, t.relname, i.relname, ix.indisvalid, ix.indisready
                    FROM pg_index ix
                    JOIN pg_class i ON i.oid = ix.indexrelid
                    JOIN pg_class t ON t.oid = ix.indrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    WHERE n.nspname = 'public'
                      AND (NOT ix.indisvalid OR NOT ix.indisready)
                    """
                )
            ).fetchall()
            if invalid_indexes:
                raise RuntimeError(
                    f"Found invalid or unready indexes in public schema: {invalid_indexes}"
                )

            diffs = compare_metadata(migration_ctx, Base.metadata)
            extension_diffs: list[str] = []
            application_diffs: list[str] = []

            for diff in diffs:
                op = diff[0] if isinstance(diff, tuple) else "column_diff"
                if op == "remove_table":
                    table = diff[1]
                    if table.name in extension_table_names:
                        schema = table.schema or next(
                            (s for (s, n) in extension_tables if n == table.name),
                            "unknown",
                        )
                        ext_name = extension_tables.get((schema, table.name), "extension")
                        extension_diffs.append(f"remove_table:{schema}.{table.name}({ext_name})")
                        continue
                elif op == "remove_index":
                    index = diff[1]
                    if (
                        index.table.name in extension_table_names
                        or index.name in extension_index_names
                    ):
                        extension_diffs.append(
                            f"remove_index:{index.table.name}.{index.name}"
                        )
                        continue
                application_diffs.append(repr(diff))

            return {
                "alembic_head": expected_head,
                "database_revision": current_rev,
                "extension_tables_verified": len(extension_tables),
                "extension_diffs_count": len(extension_diffs),
                "application_diffs_count": len(application_diffs),
                "application_diffs": application_diffs,
            }
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify GramLens application ORM/database schema parity."
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="Optional SQLAlchemy database URL override (defaults to settings DATABASE_URL).",
    )
    args = parser.parse_args(argv)
    database_url = args.database_url or get_settings().database_url
    report = verify_application_schema_parity(database_url)
    print(
        f"Schema parity check: head={report['alembic_head']}, "
        f"revision={report['database_revision']}, "
        f"verified_extension_objects={report['extension_tables_verified']}, "
        f"extension_diffs={report['extension_diffs_count']}, "
        f"application_diffs={report['application_diffs_count']}"
    )
    if report["application_diffs_count"] > 0:
        for item in report["application_diffs"]:
            print(f"ERROR app diff: {item}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
