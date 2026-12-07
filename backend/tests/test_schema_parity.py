"""Application schema parity integration test against the disposable PostGIS database."""

import os
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts.verify_schema_parity import verify_application_schema_parity  # noqa: E402
from tests.database_url import get_test_database_url  # noqa: E402


@pytest.mark.skipif(
    os.getenv("RUN_DB_INTEGRATION", "1") != "1",
    reason="Database integration tests disabled",
)
def test_application_orm_matches_migrated_postgis_catalog() -> None:
    database_url = get_test_database_url()
    report = verify_application_schema_parity(database_url)

    assert report["database_revision"] == report["alembic_head"]
    assert report["extension_tables_verified"] >= 1
    assert report["application_diffs_count"] == 0
    assert report["application_diffs"] == []
