"""Reproducible Khordha pilot source-validation and payload-safety tests."""

import math
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts import khordha_pilot  # noqa: E402
from scripts.khordha_pilot import (  # noqa: E402
    SOURCE_FILES,
    PilotValidationError,
    import_pilot,
    json_safe,
    validate_import_target,
    validate_sources,
)


def test_khordha_pilot_sources_validate_exact_expected_counts() -> None:
    report = validate_sources()

    assert report["geography_features"] == 95
    assert report["population_csv_rows"] == 87
    assert report["population_imported_rows"] == 83
    assert report["population"] == 37388
    assert report["households"] == 7864
    assert report["roads_orams_raw"] == 56
    assert report["roads_osm_raw"] == 919
    assert report["osm_facilities"] == 31
    assert report["dhh_staged"] == 60
    assert report["road_duplicate_candidates"] == 326


def test_khordha_pilot_missing_source_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    missing = BACKEND_ROOT / "missing-khordha-geography.geojson"
    monkeypatch.setitem(SOURCE_FILES, "geography", missing)

    with pytest.raises(PilotValidationError, match="Missing required source file"):
        validate_sources()


def test_khordha_pilot_json_payload_sanitizes_nan_and_numpy_values() -> None:
    payload = {
        "name": "Sample",
        "missing": float("nan"),
        "infinite": math.inf,
        "nested": {"number": 31.0},
    }

    sanitized = json_safe(payload)

    assert sanitized["name"] == "Sample"
    assert sanitized["missing"] is None
    assert sanitized["nested"]["number"] == 31.0


def test_import_refuses_protected_gramlens_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(khordha_pilot, "validate_sources", lambda: {})

    with pytest.raises(PilotValidationError, match="protected 'gramlens' database"):
        import_pilot(
            "postgresql+psycopg://gramlens:gramlens_dev_password@localhost:5433/gramlens"
        )


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql+psycopg://user:pass@remote.example/gramlens_validation_remote",
        "postgresql+psycopg://user:pass@localhost:5433/other_database",
    ],
)
def test_import_refuses_non_local_or_unapproved_database(
    database_url: str,
) -> None:
    with pytest.raises(PilotValidationError, match="local PostgreSQL database"):
        validate_import_target(database_url)


def test_import_rolls_back_all_base_records_when_a_stage_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    database_url = f"sqlite:///{(tmp_path / 'gramlens_validation_rollback.db').as_posix()}"
    setup_engine = create_engine(database_url)
    with setup_engine.begin() as connection:
        connection.execute(text("CREATE TABLE import_records (stage TEXT NOT NULL)"))
    setup_engine.dispose()

    def add_record(session, organization, actor):
        session.execute(text("INSERT INTO import_records (stage) VALUES ('imported')"))
        return {}

    def fail_facilities(_session, _organization, _actor):
        raise RuntimeError("Injected facility stage failure")

    monkeypatch.setattr(khordha_pilot, "validate_sources", lambda: {})
    monkeypatch.setattr(khordha_pilot, "run_migrations", lambda _url: None)
    monkeypatch.setattr(
        khordha_pilot,
        "ensure_pilot_context",
        lambda _session: (object(), object()),
    )
    monkeypatch.setattr(khordha_pilot, "import_geography", add_record)
    monkeypatch.setattr(khordha_pilot, "import_population", add_record)
    monkeypatch.setattr(khordha_pilot, "import_roads", add_record)
    monkeypatch.setattr(khordha_pilot, "import_facilities", fail_facilities)

    with pytest.raises(RuntimeError, match="Injected facility stage failure"):
        import_pilot(database_url)

    verify_engine = create_engine(database_url)
    with verify_engine.connect() as connection:
        count = connection.scalar(text("SELECT count(*) FROM import_records"))
    verify_engine.dispose()

    assert count == 0


def test_cli_requires_explicit_database_url_without_default_password(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    for cmd in ("import", "verify"):
        exit_code = khordha_pilot.main([cmd])
        captured = capsys.readouterr()
        assert exit_code == 1
        assert "Provide --database-url or set DATABASE_URL" in captured.err
        assert "gramlens_dev_password" not in captured.err
