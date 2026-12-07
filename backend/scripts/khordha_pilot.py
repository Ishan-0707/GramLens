"""Deterministic Khordha pilot source validation and database import."""
# ruff: noqa: E402

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from geoalchemy2.shape import from_shape
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.models.accessibility import (
    AccessibilityAnalysisRun,
    RoadNetworkDataset,
    RoadSegment,
)
from app.models.assessment import (
    PopulationObservation,
    RegionalProfileSnapshot,
    VillageProfileSnapshot,
)
from app.models.auth import Organization, Role, User, UserRole
from app.models.gaps import GapAnalysisRun, VillageInfrastructureGap
from app.models.geo import DataSource, GeographicEntity, GeoIngestionBatch
from app.models.infrastructure import (
    Facility,
    FacilityProvenanceRecord,
    InfrastructureCategory,
    InfrastructureFacilityType,
)
from app.models.recommendations import RecommendationRun
from app.modules.accessibility.road_ingestion import ingest_road_geojson
from app.modules.accessibility.schemas import AccessibilityRunRequest
from app.modules.accessibility.service import run_accessibility_analysis
from app.modules.assessment.service import (
    generate_regional_profile,
    generate_village_profile,
)
from app.modules.gaps.schemas import GapRunRequest
from app.modules.gaps.service import run_gap_detection_analysis
from app.modules.geo.spatial import normalize_geo_name, process_geometry
from app.modules.recommendations.schemas import RecommendationRunRequest
from app.modules.recommendations.service import generate_recommendation_run

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
DATA_ROOT = REPO_ROOT / "data" / "khordha_pilot"
PROCESSED_ROOT = DATA_ROOT / "processed"
VALIDATION_ROOT = DATA_ROOT / "validation"

PILOT_ORG_ID = uuid.UUID("b1e15e0f-5583-4349-891d-741719d7fce9")
PILOT_ORG_SLUG = "khordha-development-pilot-org"
PILOT_ACTOR_EMAIL = "dev.planner@gramlens.local"
PILOT_ACTOR_SUB = "dev-local-khordha-pilot"

SOURCE_FILES = {
    "geography": PROCESSED_ROOT / "khordha_pilot_geography.geojson",
    "population": PROCESSED_ROOT / "khordha_pilot_population_census2011.csv",
    "roads_orams": PROCESSED_ROOT / "khordha_pilot_roads_orams.geojson",
    "roads_osm": PROCESSED_ROOT / "khordha_pilot_roads_osm.geojson",
    "facilities": PROCESSED_ROOT / "khordha_pilot_facilities_osm.csv",
    "dhh_staged": PROCESSED_ROOT / "khordha_health_facilities_normalized.csv",
    "road_duplicates": VALIDATION_ROOT / "road_duplicate_candidates.csv",
}

EXPECTED_SHA256 = {
    "geography": "25e354bafd9b54f3b053160440673165c3b6dd0eb7f78a560ba59adda1c37459",
    "population": "76321ef9ce5b15d60cf0950b4fd8a5df74b2a487779137919370dcecbad355b0",
    "roads_orams": "37596d5b6828225624f52e1386586fa664699137405467d4a6eb19870e1919bb",
    "roads_osm": "e3832f9175254f31a5a8c74e909fa07a53f4a7baf1554df0897adc417c6476b0",
    "facilities": "a5c00b9df909a5d817d31ff82b5adeafe032755cfa3b3aec6ac56eb80ff562a7",
}

EXPECTED_COUNTS = {
    "geography_features": 95,
    "geography_entities": 96,
    "population_rows": 87,
    "population_imported": 83,
    "population": 37388,
    "households": 7864,
    "roads_orams_raw": 56,
    "roads_osm_raw": 919,
    "roads_total": 920,
    "facilities": 31,
    "dhh_staged": 60,
    "road_duplicate_candidates": 326,
}


class PilotValidationError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, float) and (value != value):
        return None
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def validate_sources() -> dict[str, Any]:
    for _key, path in SOURCE_FILES.items():
        if not path.is_file():
            raise PilotValidationError(f"Missing required source file: {path}")

    for key in ("geography", "population", "roads_orams", "roads_osm", "facilities"):
        actual = sha256(SOURCE_FILES[key])
        expected = EXPECTED_SHA256[key]
        if actual != expected:
            raise PilotValidationError(
                f"Checksum mismatch for {key}: expected {expected}, found {actual}"
            )

    geography = gpd.read_file(SOURCE_FILES["geography"])
    population = pd.read_csv(SOURCE_FILES["population"])
    roads_orams = gpd.read_file(SOURCE_FILES["roads_orams"])
    roads_osm = gpd.read_file(SOURCE_FILES["roads_osm"])
    facilities = pd.read_csv(SOURCE_FILES["facilities"])
    dhh = pd.read_csv(SOURCE_FILES["dhh_staged"])
    road_duplicates = pd.read_csv(SOURCE_FILES["road_duplicates"])

    if str(geography.crs) != "EPSG:4326":
        raise PilotValidationError(f"Geography CRS must be EPSG:4326, found {geography.crs}")
    if len(geography) != EXPECTED_COUNTS["geography_features"]:
        raise PilotValidationError(
            f"Geography feature count mismatch: expected 95, found {len(geography)}"
        )
    if str(roads_orams.crs) != "EPSG:4326" or str(roads_osm.crs) != "EPSG:4326":
        raise PilotValidationError("Road datasets must use EPSG:4326")
    if len(roads_orams) != EXPECTED_COUNTS["roads_orams_raw"]:
        raise PilotValidationError("O-RAMS road raw feature count mismatch")
    if len(roads_osm) != EXPECTED_COUNTS["roads_osm_raw"]:
        raise PilotValidationError("OSM road raw feature count mismatch")

    exact_population = population[
        population["matched_in_orams_gp"].astype(str).str.lower() == "true"
    ]
    if len(population) != EXPECTED_COUNTS["population_rows"]:
        raise PilotValidationError("Population CSV row count mismatch")
    if len(exact_population) != EXPECTED_COUNTS["population_imported"]:
        raise PilotValidationError("Exact-match population row count mismatch")
    population_sum = int(exact_population["total_population"].sum())
    household_sum = int(exact_population["household_count"].sum())
    if population_sum != EXPECTED_COUNTS["population"]:
        raise PilotValidationError(
            f"Imported population mismatch: expected 37388, found {population_sum}"
        )
    if household_sum != EXPECTED_COUNTS["households"]:
        raise PilotValidationError(
            f"Imported household mismatch: expected 7864, found {household_sum}"
        )
    if len(facilities) != EXPECTED_COUNTS["facilities"]:
        raise PilotValidationError("OSM facility row count mismatch")
    if len(dhh) != EXPECTED_COUNTS["dhh_staged"]:
        raise PilotValidationError("DHH staged facility count mismatch")
    if len(road_duplicates) != EXPECTED_COUNTS["road_duplicate_candidates"]:
        raise PilotValidationError("Road duplicate candidate count mismatch")

    invalid_geometries = geography[~geography.geometry.is_valid]
    if len(invalid_geometries):
        raise PilotValidationError(
            f"{len(invalid_geometries)} invalid unrepaired geography geometries"
        )

    return {
        "geography_features": len(geography),
        "population_csv_rows": len(population),
        "population_imported_rows": len(exact_population),
        "population": population_sum,
        "households": household_sum,
        "roads_orams_raw": len(roads_orams),
        "roads_osm_raw": len(roads_osm),
        "osm_facilities": len(facilities),
        "dhh_staged": len(dhh),
        "road_duplicate_candidates": len(road_duplicates),
        "checksums": {
            key: sha256(SOURCE_FILES[key]) for key in SOURCE_FILES if key in EXPECTED_SHA256
        },
    }


def run_migrations(database_url: str) -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise PilotValidationError(f"Alembic migration failed:\n{result.stdout}\n{result.stderr}")


def stable_uuid(namespace: str, value: str) -> uuid.UUID:
    return uuid.uuid5(uuid.UUID("2fc1dd6c-a1a9-4b5f-ae6d-9b6fd9a91b6e"), f"{namespace}:{value}")


def ensure_pilot_context(session: Session) -> tuple[Organization, User]:
    organization = session.get(Organization, PILOT_ORG_ID)
    if organization is None:
        organization = Organization(
            id=PILOT_ORG_ID,
            name="Khordha Development Pilot Org",
            slug=PILOT_ORG_SLUG,
            org_type="district_office",
            region_code="386",
            is_active=True,
        )
        session.add(organization)
        session.flush()

    actor = session.scalar(select(User).where(User.email == PILOT_ACTOR_EMAIL))
    if actor is None:
        actor = User(
            id=stable_uuid("user", PILOT_ACTOR_EMAIL),
            supabase_user_id=PILOT_ACTOR_SUB,
            email=PILOT_ACTOR_EMAIL,
            full_name="GramLens Pilot Planner",
            organization_id=organization.id,
            assigned_region_code="386",
            account_status="active",
        )
        session.add(actor)
        session.flush()

    super_role = session.scalar(select(Role).where(Role.name == "super_admin"))
    if super_role is not None:
        user_role = session.scalar(
            select(UserRole).where(
                UserRole.user_id == actor.id,
                UserRole.role_id == super_role.id,
            )
        )
        if user_role is None:
            session.add(UserRole(user_id=actor.id, role_id=super_role.id, assigned_by=None))
    session.flush()
    return organization, actor


def import_geography(session: Session, organization: Organization, actor: User) -> dict[str, int]:
    geography = gpd.read_file(SOURCE_FILES["geography"]).to_crs("EPSG:4326")
    gov_source = session.scalar(select(DataSource).where(DataSource.code == "gov_gis_boundary"))
    if gov_source is None:
        gov_source = DataSource(
            code="gov_gis_boundary",
            name="Government Administrative GIS Boundary",
            source_type="official_gis",
            authority_name="O-RAMS / Odisha Government",
            source_url=None,
            license="Government Open Data",
            default_epistemic_tier="verified",
            description="Khordha pilot reconciled administrative boundaries.",
            is_official=True,
        )
        session.add(gov_source)
        session.flush()

    batch_id = stable_uuid("geo-batch", sha256(SOURCE_FILES["geography"]))
    batch = session.get(GeoIngestionBatch, batch_id)
    if batch is None:
        batch = GeoIngestionBatch(
            id=batch_id,
            organization_id=organization.id,
            uploaded_by_user_id=actor.id,
            data_source_id=gov_source.id,
            filename=SOURCE_FILES["geography"].name,
            file_format="geojson",
            file_checksum_sha256=sha256(SOURCE_FILES["geography"]),
            source_crs="EPSG:4326",
            mode="commit",
            status="committed",
            epistemic_tier="verified",
            is_synthetic=False,
            total_records=len(geography),
            valid_records=len(geography),
            imported_records=0,
            updated_records=0,
            summary_json={"source": "khordha_pilot_geography"},
        )
        session.add(batch)
        session.flush()

    created = 0
    updated = 0
    external_map: dict[str, GeographicEntity] = {}

    def upsert(entity_row: dict[str, Any], parent: GeographicEntity | None) -> GeographicEntity:
        nonlocal created, updated
        ext_code = str(entity_row["external_source_code"])
        existing = session.scalar(
            select(GeographicEntity).where(
                GeographicEntity.organization_id == organization.id,
                GeographicEntity.external_source_code == ext_code,
                GeographicEntity.is_active.is_(True),
            )
        )
        if existing is not None:
            external_map[ext_code] = existing
            return existing

        geom_result = process_geometry(
            entity_row["geometry"],
            allow_repair=True,
            simplify_tolerance_deg=0.001,
        )
        if geom_result.error_code is not None or geom_result.boundary is None:
            raise PilotValidationError(
                f"Invalid geometry for {entity_row['official_name']}: "
                f"{geom_result.error_code} {geom_result.error_message}"
            )

        admin_level = str(entity_row["admin_level"])
        state = None
        district = None
        if admin_level == "state":
            state = None
            district = None
        elif admin_level == "district":
            state = external_map.get("LGD_STATE:21")
            district = None
        elif parent is not None:
            state = parent.state_id and session.get(GeographicEntity, parent.state_id)
            if state is None:
                state = external_map.get("LGD_STATE:21")
            district = parent.district_id and session.get(GeographicEntity, parent.district_id)
            if district is None:
                district = external_map.get("LGD_DISTRICT:386")

        entity_id = stable_uuid("geo", ext_code)
        hierarchy_path = (
            f"{parent.hierarchy_path}/{entity_id}"
            if parent and parent.hierarchy_path
            else str(entity_id)
        )
        depth = parent.hierarchy_depth + 1 if parent else 0

        entity = GeographicEntity(
            id=entity_id,
            organization_id=organization.id,
            admin_level=admin_level,
            local_level_label=str(entity_row.get("local_level_label"))
            if entity_row.get("local_level_label")
            else None,
            official_name=str(entity_row["official_name"]),
            normalized_name=normalize_geo_name(str(entity_row["official_name"])),
            lgd_code=(str(entity_row["lgd_code"]) if pd.notna(entity_row["lgd_code"]) else None),
            lgd_status=("verified" if pd.notna(entity_row["lgd_code"]) else "unavailable"),
            census_code=(
                str(entity_row["census_code"]) if pd.notna(entity_row["census_code"]) else None
            ),
            external_source_code=ext_code,
            parent_id=parent.id if parent else None,
            state_id=(entity_id if admin_level == "state" else (state.id if state else None)),
            district_id=(
                entity_id if admin_level == "district" else (district.id if district else None)
            ),
            hierarchy_depth=depth,
            hierarchy_path=hierarchy_path,
            aliases_json=[],
            source_crs="EPSG:4326",
            boundary_geom=from_shape(geom_result.boundary, srid=4326),
            boundary_simplified_geom=(
                from_shape(geom_result.boundary_simplified, srid=4326)
                if geom_result.boundary_simplified is not None
                else None
            ),
            source_raw_geom=(
                from_shape(geom_result.source_raw, srid=4326)
                if geom_result.source_raw is not None
                else None
            ),
            centroid_geom=from_shape(geom_result.centroid, srid=4326),
            area_sq_km=geom_result.area_sq_km,
            area_source="calculated_epsg7755",
            geometry_status=geom_result.geometry_status,
            geometry_repair_note=geom_result.repair_note,
            data_source_id=gov_source.id,
            ingestion_batch_id=batch.id,
            source_record_ref=str(entity_row.get("source_record_ref") or ext_code),
            epistemic_tier=(
                "official_outdated" if admin_level in {"gram_panchayat", "village"} else "verified"
            ),
            verification_status="verified",
            confidence_score=0.95 if admin_level in {"state", "district", "block"} else 0.8,
            is_synthetic=False,
            is_active=True,
        )
        session.add(entity)
        session.flush()
        external_map[ext_code] = entity
        created += 1
        return entity

    state = session.scalar(
        select(GeographicEntity).where(
            GeographicEntity.organization_id == organization.id,
            GeographicEntity.admin_level == "state",
            GeographicEntity.lgd_code == "21",
            GeographicEntity.is_active.is_(True),
        )
    )
    if state is None:
        state = GeographicEntity(
            id=stable_uuid("geo", "LGD_STATE:21"),
            organization_id=organization.id,
            admin_level="state",
            official_name="Odisha",
            normalized_name="odisha",
            lgd_code="21",
            lgd_status="verified",
            external_source_code="LGD_STATE:21",
            hierarchy_depth=0,
            hierarchy_path=str(stable_uuid("geo", "LGD_STATE:21")),
            source_crs="EPSG:4326",
            data_source_id=gov_source.id,
            ingestion_batch_id=batch.id,
            source_record_ref="LGD:21",
            epistemic_tier="verified",
            verification_status="verified",
            confidence_score=1.0,
            is_synthetic=False,
            is_active=True,
        )
        session.add(state)
        session.flush()
        created += 1
    external_map["LGD_STATE:21"] = state

    for _, row in geography.iterrows():
        entity_row = row.to_dict()
        if str(entity_row["admin_level"]) == "district":
            district = upsert(entity_row, state)
            external_map["LGD_DISTRICT:386"] = district
            district.state_id = state.id

    for level in ("block", "gram_panchayat", "village"):
        for _, row in geography[geography["admin_level"] == level].iterrows():
            entity_row = row.to_dict()
            parent_code = (
                str(entity_row["parent_lgd_code"])
                if pd.notna(entity_row.get("parent_lgd_code"))
                else str(entity_row["parent_external_code"])
                if pd.notna(entity_row.get("parent_external_code"))
                else None
            )
            parent = external_map.get(parent_code) if parent_code else None
            if level == "block":
                parent = external_map.get("LGD_DISTRICT:386")
            upsert(entity_row, parent)

    batch.imported_records = created
    batch.updated_records = updated
    session.flush()
    return {
        "created": created,
        "updated": updated,
        "entities": int(
            session.scalar(
                select(func.count())
                .select_from(GeographicEntity)
                .where(
                    GeographicEntity.organization_id == organization.id,
                    GeographicEntity.is_synthetic.is_(False),
                    GeographicEntity.is_active.is_(True),
                )
            )
            or 0
        ),
    }


def import_population(session: Session, organization: Organization, actor: User) -> dict[str, int]:
    population = pd.read_csv(SOURCE_FILES["population"])
    population = population[
        population["matched_in_orams_gp"].astype(str).str.lower() == "true"
    ].copy()
    created = 0
    for _, row in population.iterrows():
        census_code = str(row["census_2011_village_code"]).strip()
        village = session.scalar(
            select(GeographicEntity).where(
                GeographicEntity.organization_id == organization.id,
                GeographicEntity.census_code == census_code,
                GeographicEntity.admin_level == "village",
                GeographicEntity.is_active.is_(True),
            )
        )
        if village is None:
            raise PilotValidationError(
                f"Population row census code {census_code} has no geographic entity"
            )

        obs_id = stable_uuid("population", f"{census_code}:2011")
        existing = session.get(PopulationObservation, obs_id)
        if existing is not None:
            continue

        demand = {
            "sc_population": int(row["sc_population"]) if pd.notna(row["sc_population"]) else None,
            "st_population": int(row["st_population"]) if pd.notna(row["st_population"]) else None,
            "total_workers": int(row["total_workers"]) if pd.notna(row["total_workers"]) else None,
            "male_population": int(row["male_population"])
            if pd.notna(row["male_population"])
            else None,
            "female_population": int(row["female_population"])
            if pd.notna(row["female_population"])
            else None,
            "literate_population": int(row["literate_population"])
            if pd.notna(row["literate_population"])
            else None,
            "child_0_6_population": int(row["child_0_6_population"])
            if pd.notna(row["child_0_6_population"])
            else None,
            "census_2011_village_code": census_code,
        }
        observation = PopulationObservation(
            id=obs_id,
            organization_id=organization.id,
            geographic_entity_id=village.id,
            reference_year=2011,
            observation_period="decennial_census_2011",
            measurement_definition=str(row["measurement_definition"]),
            total_population=int(row["total_population"]),
            household_count=int(row["household_count"]),
            age_distribution_json={},
            demand_indicators_json=demand,
            source_name=str(row["source_name"]),
            source_type="official_census",
            verification_status="verified",
            epistemic_classification="official_outdated",
            confidence_level="medium",
            notes=str(row["notes"]),
            is_synthetic=False,
            is_active=True,
            created_by=actor.id,
        )
        session.add(observation)
        created += 1
    session.flush()
    return {
        "created": created,
        "observations": int(
            session.scalar(
                select(func.count())
                .select_from(PopulationObservation)
                .where(
                    PopulationObservation.organization_id == organization.id,
                    PopulationObservation.is_synthetic.is_(False),
                    PopulationObservation.is_active.is_(True),
                )
            )
            or 0
        ),
        "population": int(
            session.scalar(
                select(func.coalesce(func.sum(PopulationObservation.total_population), 0)).where(
                    PopulationObservation.organization_id == organization.id,
                    PopulationObservation.is_synthetic.is_(False),
                    PopulationObservation.is_active.is_(True),
                )
            )
            or 0
        ),
        "households": int(
            session.scalar(
                select(func.coalesce(func.sum(PopulationObservation.household_count), 0)).where(
                    PopulationObservation.organization_id == organization.id,
                    PopulationObservation.is_synthetic.is_(False),
                    PopulationObservation.is_active.is_(True),
                )
            )
            or 0
        ),
    }


def import_roads(session: Session, organization: Organization, actor: User) -> dict[str, Any]:
    district = session.scalar(
        select(GeographicEntity).where(
            GeographicEntity.organization_id == organization.id,
            GeographicEntity.lgd_code == "386",
            GeographicEntity.admin_level == "district",
            GeographicEntity.is_active.is_(True),
        )
    )
    if district is None:
        raise PilotValidationError("Khordha district entity is missing")

    configs = [
        (
            "khordha_pilot_orams_roads",
            "Khordha O-RAMS Roads",
            "O-RAMS",
            "state_pwd",
            "State PWD / O-RAMS",
            "official_verified",
            SOURCE_FILES["roads_orams"],
        ),
        (
            "khordha_pilot_osm_roads",
            "Khordha OSM Roads",
            "OpenStreetMap",
            "osm",
            "ODbL 1.0",
            "user_submitted",
            SOURCE_FILES["roads_osm"],
        ),
    ]
    results: dict[str, Any] = {}
    for code, name, source_name, source_type, license_info, epistemic, path in configs:
        existing = session.scalar(
            select(RoadNetworkDataset).where(
                RoadNetworkDataset.organization_id == organization.id,
                RoadNetworkDataset.dataset_code == code,
            )
        )
        if existing is not None:
            results[code] = {"created": False, "dataset_id": str(existing.id)}
            continue
        dataset, report = ingest_road_geojson(
            session,
            raw_bytes=path.read_bytes(),
            organization_id=organization.id,
            region_entity_id=district.id,
            dataset_code=code,
            name=name,
            source_name=source_name,
            source_type=source_type,
            license_info=license_info,
            publication_date=None,
            epistemic_classification=epistemic,
            snap_tolerance_meters=15.0,
            is_synthetic=False,
            actor_user_id=actor.id,
            source_crs="EPSG:4326",
        )
        results[code] = {
            "created": True,
            "dataset_id": str(dataset.id),
            "valid_segments": report.valid_segments,
            "rejected_segments": report.rejected_segments,
        }
    session.flush()
    segment_count = int(
        session.scalar(
            select(func.count())
            .select_from(RoadSegment)
            .where(RoadSegment.organization_id == organization.id)
        )
        or 0
    )
    return {"datasets": results, "segments": segment_count}


def import_facilities(session: Session, organization: Organization, actor: User) -> dict[str, int]:
    rows = pd.read_csv(SOURCE_FILES["facilities"])
    created = 0
    unresolved = 0
    for _, row in rows.iterrows():
        ext_id = str(row["external_identifier"]).strip()
        existing = session.scalar(
            select(Facility).where(
                Facility.organization_id == organization.id,
                Facility.external_identifier == ext_id,
                Facility.is_active.is_(True),
            )
        )
        if existing is not None:
            continue

        census_code = str(row["census_2011_village_code"]).strip()
        geo = None
        if census_code and census_code.lower() != "nan":
            geo = session.scalar(
                select(GeographicEntity).where(
                    GeographicEntity.organization_id == organization.id,
                    GeographicEntity.census_code == census_code,
                    GeographicEntity.admin_level == "village",
                    GeographicEntity.is_active.is_(True),
                )
            )
        if geo is None:
            geo_name = str(row["village_name"]).strip()
            geo = session.scalar(
                select(GeographicEntity).where(
                    GeographicEntity.organization_id == organization.id,
                    GeographicEntity.normalized_name == normalize_geo_name(geo_name),
                    GeographicEntity.admin_level == "village",
                    GeographicEntity.is_active.is_(True),
                )
            )
        if geo is None:
            unresolved += 1
            continue

        category = session.scalar(
            select(InfrastructureCategory).where(
                InfrastructureCategory.code == str(row["category_code"])
            )
        )
        facility_type = (
            session.scalar(
                select(InfrastructureFacilityType).where(
                    InfrastructureFacilityType.category_id == category.id,
                    InfrastructureFacilityType.code == str(row["facility_type_code"]),
                )
            )
            if category is not None
            else None
        )
        if category is None or facility_type is None:
            unresolved += 1
            continue

        lat = float(row["latitude"])
        lng = float(row["longitude"])
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            unresolved += 1
            continue

        facility = Facility(
            id=stable_uuid("facility", ext_id),
            organization_id=organization.id,
            geographic_entity_id=geo.id,
            category_id=category.id,
            facility_type_id=facility_type.id,
            facility_name=str(row["facility_name"]),
            normalized_name=normalize_geo_name(str(row["facility_name"])),
            latitude=lat,
            longitude=lng,
            location_geom=from_shape(__import__("shapely").geometry.Point(lng, lat), srid=4326),
            ownership_type=(
                str(row["ownership_type"]).lower()
                if str(row["ownership_type"]).lower()
                in {"government", "private", "community", "ppp", "ngo", "unknown"}
                else "unknown"
            ),
            managing_authority=(
                str(row["managing_authority"]) if pd.notna(row["managing_authority"]) else None
            ),
            external_identifier=ext_id,
            operational_status="unknown",
            physical_condition="not_assessed",
            attributes_json={},
            verification_status="unverified",
            epistemic_classification="user_submitted",
            data_quality_status="partial",
            data_quality_issues=["unverified_location", "operational_status_unknown"],
            is_synthetic=False,
            is_active=True,
            created_by=actor.id,
        )
        session.add(facility)
        session.flush()
        session.add(
            FacilityProvenanceRecord(
                id=stable_uuid("facility-provenance", ext_id),
                facility_id=facility.id,
                organization_id=organization.id,
                source_type="other_documented",
                source_name=str(row["source_name"]),
                source_organization="OpenStreetMap",
                source_url="https://www.openstreetmap.org/",
                ingestion_method="bulk_csv",
                external_identifier=ext_id,
                source_checksum=sha256(SOURCE_FILES["facilities"]),
                epistemic_classification="user_submitted",
                verification_status="unverified",
                is_conflicting=False,
                observed_payload=json_safe(row.to_dict()),
                created_by=actor.id,
            )
        )
        created += 1
    session.flush()
    return {
        "created": created,
        "unresolved": unresolved,
        "facilities": int(
            session.scalar(
                select(func.count())
                .select_from(Facility)
                .where(
                    Facility.organization_id == organization.id,
                    Facility.is_synthetic.is_(False),
                    Facility.is_active.is_(True),
                )
            )
            or 0
        ),
    }


def get_integrity(session: Session, organization: Organization) -> dict[str, Any]:
    geography_count = int(
        session.scalar(
            select(func.count())
            .select_from(GeographicEntity)
            .where(
                GeographicEntity.organization_id == organization.id,
                GeographicEntity.is_synthetic.is_(False),
                GeographicEntity.is_active.is_(True),
            )
        )
        or 0
    )
    population_count = int(
        session.scalar(
            select(func.count())
            .select_from(PopulationObservation)
            .where(
                PopulationObservation.organization_id == organization.id,
                PopulationObservation.is_synthetic.is_(False),
                PopulationObservation.is_active.is_(True),
            )
        )
        or 0
    )
    population_total = int(
        session.scalar(
            select(func.coalesce(func.sum(PopulationObservation.total_population), 0)).where(
                PopulationObservation.organization_id == organization.id,
                PopulationObservation.is_synthetic.is_(False),
            )
        )
        or 0
    )
    household_total = int(
        session.scalar(
            select(func.coalesce(func.sum(PopulationObservation.household_count), 0)).where(
                PopulationObservation.organization_id == organization.id,
                PopulationObservation.is_synthetic.is_(False),
            )
        )
        or 0
    )
    road_segment_count = int(
        session.scalar(
            select(func.count())
            .select_from(RoadSegment)
            .where(RoadSegment.organization_id == organization.id)
        )
        or 0
    )
    facility_count = int(
        session.scalar(
            select(func.count())
            .select_from(Facility)
            .where(
                Facility.organization_id == organization.id,
                Facility.is_synthetic.is_(False),
                Facility.is_active.is_(True),
            )
        )
        or 0
    )
    return {
        "geographic_entities": geography_count,
        "population_observations": population_count,
        "imported_population": population_total,
        "imported_households": household_total,
        "road_segments": road_segment_count,
        "facilities": facility_count,
        "dhh_records_imported": 0,
        "road_duplicate_candidates": EXPECTED_COUNTS["road_duplicate_candidates"],
        "reconciliation_total_not_substituted": True,
    }


def derive_pilot_intelligence(
    session: Session,
    organization: Organization,
    actor: User,
) -> dict[str, Any]:
    result: dict[str, Any] = {}

    villages = list(
        session.scalars(
            select(GeographicEntity).where(
                GeographicEntity.organization_id == organization.id,
                GeographicEntity.admin_level == "village",
                GeographicEntity.is_synthetic.is_(False),
                GeographicEntity.is_active.is_(True),
            )
        ).all()
    )
    profiles_created = 0
    for village in villages:
        existing = session.scalar(
            select(VillageProfileSnapshot).where(
                VillageProfileSnapshot.organization_id == organization.id,
                VillageProfileSnapshot.geographic_entity_id == village.id,
            )
        )
        if existing is None:
            generate_village_profile(
                session,
                actor=actor,
                village_id=village.id,
                methodology_version_code="v1.0-phase5",
            )
            profiles_created += 1
    result["village_profiles_created"] = profiles_created

    regional_created = 0
    regions = list(
        session.scalars(
            select(GeographicEntity).where(
                GeographicEntity.organization_id == organization.id,
                GeographicEntity.admin_level.in_(["district", "gram_panchayat"]),
                GeographicEntity.is_synthetic.is_(False),
                GeographicEntity.is_active.is_(True),
            )
        ).all()
    )
    for region in regions:
        existing = session.scalar(
            select(RegionalProfileSnapshot).where(
                RegionalProfileSnapshot.organization_id == organization.id,
                RegionalProfileSnapshot.geographic_entity_id == region.id,
            )
        )
        if existing is None:
            generate_regional_profile(
                session,
                actor=actor,
                region_id=region.id,
                methodology_version_code="v1.0-phase5",
                include_synthetic=False,
            )
            regional_created += 1
    result["regional_profiles_created"] = regional_created

    district = session.scalar(
        select(GeographicEntity).where(
            GeographicEntity.organization_id == organization.id,
            GeographicEntity.admin_level == "district",
            GeographicEntity.lgd_code == "386",
            GeographicEntity.is_active.is_(True),
        )
    )
    osm_dataset = session.scalar(
        select(RoadNetworkDataset).where(
            RoadNetworkDataset.organization_id == organization.id,
            RoadNetworkDataset.dataset_code == "khordha_pilot_osm_roads",
            RoadNetworkDataset.is_active.is_(True),
        )
    )

    accessibility_runs: list[str] = []
    if district is not None and osm_dataset is not None:
        for category in ("healthcare", "education"):
            existing = session.scalar(
                select(AccessibilityAnalysisRun).where(
                    AccessibilityAnalysisRun.organization_id == organization.id,
                    AccessibilityAnalysisRun.region_entity_id == district.id,
                    AccessibilityAnalysisRun.dataset_id == osm_dataset.id,
                    AccessibilityAnalysisRun.facility_category_code == category,
                )
            )
            if existing is not None:
                accessibility_runs.append(str(existing.id))
                continue
            run = run_accessibility_analysis(
                session,
                actor=actor,
                payload=AccessibilityRunRequest(
                    region_entity_id=district.id,
                    dataset_id=osm_dataset.id,
                    methodology_version_code="v1.0-phase6",
                    facility_category_code=category,
                    travel_mode="motorized",
                    season_mode="dry",
                    include_synthetic=False,
                ),
            )
            accessibility_runs.append(str(run.id))
    result["accessibility_runs"] = accessibility_runs

    gap_run = session.scalar(
        select(GapAnalysisRun)
        .where(GapAnalysisRun.organization_id == organization.id)
        .order_by(GapAnalysisRun.created_at.desc())
    )
    latest_gap_valid = False
    if gap_run is not None:
        total = int(
            session.scalar(
                select(func.count())
                .select_from(VillageInfrastructureGap)
                .where(VillageInfrastructureGap.run_id == gap_run.id)
            )
            or 0
        )
        latest_gap_valid = total == 840
    if not latest_gap_valid:
        gap = run_gap_detection_analysis(
            session,
            actor=actor,
            payload=GapRunRequest(
                region_entity_id=district.id if district is not None else None,
                methodology_version_code="v1.0-phase7-plain",
                accessibility_run_id=(
                    uuid.UUID(accessibility_runs[0]) if accessibility_runs else None
                ),
                include_synthetic=False,
            ),
        )
        gap_run = session.get(GapAnalysisRun, gap.id)
    result["gap_run_id"] = str(gap_run.id) if gap_run is not None else None

    recommendation_run = None
    if gap_run is not None:
        recommendation_run = session.scalar(
            select(RecommendationRun).where(
                RecommendationRun.organization_id == organization.id,
                RecommendationRun.gap_run_id == gap_run.id,
            )
        )
        if recommendation_run is None:
            generate_recommendation_run(
                session,
                actor=actor,
                payload=RecommendationRunRequest(
                    gap_run_id=gap_run.id,
                    methodology_version_code="v1.0-phase8-baseline",
                    include_alternatives=True,
                ),
            )
            recommendation_run = session.scalar(
                select(RecommendationRun).where(
                    RecommendationRun.organization_id == organization.id,
                    RecommendationRun.gap_run_id == gap_run.id,
                )
            )
    result["recommendation_run_id"] = (
        str(recommendation_run.id) if recommendation_run is not None else None
    )
    session.commit()
    return result


def validate_import_target(database_url: str) -> None:
    parsed = make_url(database_url)
    database_name = parsed.database or ""
    if database_name.casefold() == "gramlens":
        raise PilotValidationError(
            "Refusing to import into the protected 'gramlens' database. "
            "Use a separate disposable validation database."
        )

    if parsed.drivername == "sqlite":
        if not Path(database_name).name.casefold().startswith("gramlens_validation_"):
            raise PilotValidationError(
                "SQLite imports are allowed only for explicitly named validation databases."
            )
        return

    if (
        parsed.drivername != "postgresql+psycopg"
        or parsed.host not in {"localhost", "127.0.0.1", "::1"}
        or not database_name.casefold().startswith("gramlens_validation_")
    ):
        raise PilotValidationError(
            "Pilot imports require a local PostgreSQL database named "
            "gramlens_validation_*; refusing any other target."
        )


def import_pilot(database_url: str, derive_intelligence: bool = False) -> dict[str, Any]:
    validate_import_target(database_url)
    source_validation = validate_sources()
    run_migrations(database_url)
    engine = create_engine(database_url, pool_pre_ping=True)
    with Session(engine) as session:
        with session.begin():
            organization, actor = ensure_pilot_context(session)
            geography = import_geography(session, organization, actor)
            population = import_population(session, organization, actor)
            roads = import_roads(session, organization, actor)
            facilities = import_facilities(session, organization, actor)
            integrity = get_integrity(session, organization)
    derived: dict[str, Any] = {"enabled": derive_intelligence}
    if derive_intelligence:
        with Session(engine) as derived_session:
            organization = derived_session.get(Organization, PILOT_ORG_ID)
            actor = derived_session.scalar(
                select(User).where(User.email == PILOT_ACTOR_EMAIL)
            )
            if organization is None or actor is None:
                raise PilotValidationError("Pilot context is missing after the base import.")
            derived = derive_pilot_intelligence(derived_session, organization, actor)
    engine.dispose()
    return {
        "source_validation": source_validation,
        "geography": geography,
        "population": population,
        "roads": roads,
        "facilities": facilities,
        "integrity": integrity,
        "derived_intelligence": derived,
    }


def verify_pilot(database_url: str) -> dict[str, Any]:
    source_validation = validate_sources()
    engine = create_engine(database_url, pool_pre_ping=True)
    with Session(engine) as session:
        organization = session.get(Organization, PILOT_ORG_ID)
        if organization is None:
            raise PilotValidationError(f"Pilot organization {PILOT_ORG_ID} is not present")
        integrity = get_integrity(session, organization)

        unresolved = session.scalar(
            select(func.count())
            .select_from(GeographicEntity)
            .where(
                GeographicEntity.organization_id == organization.id,
                GeographicEntity.census_code.in_(["407372", "407373", "407425", "408404"]),
            )
        )
        integrity["unresolved_census_entities"] = int(unresolved or 0)

        dhh_count = session.scalar(
            select(func.count())
            .select_from(Facility)
            .where(
                Facility.organization_id == organization.id,
                Facility.external_identifier.like("dhh:%"),
            )
        )
        integrity["dhh_records_imported"] = int(dhh_count or 0)

    engine.dispose()

    mismatches: list[str] = []
    comparisons = {
        "geographic_entities": (integrity["geographic_entities"], 96),
        "population_observations": (integrity["population_observations"], 83),
        "imported_population": (integrity["imported_population"], 37388),
        "imported_households": (integrity["imported_households"], 7864),
        "road_segments": (integrity["road_segments"], 920),
        "facilities": (integrity["facilities"], 31),
        "dhh_records_imported": (integrity["dhh_records_imported"], 0),
        "unresolved_census_entities": (integrity["unresolved_census_entities"], 0),
    }
    for name, (actual, expected) in comparisons.items():
        if actual != expected:
            mismatches.append(f"{name}: expected {expected}, found {actual}")

    if mismatches:
        raise PilotValidationError("Pilot integrity mismatch:\n" + "\n".join(mismatches))

    return {
        "source_validation": source_validation,
        "integrity": integrity,
        "verified": True,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate and deterministically import the Khordha pilot dataset"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate source files and exact counts without database changes",
    )
    validate_parser.set_defaults(command="validate")

    import_parser = subparsers.add_parser(
        "import",
        help="Run migrations and idempotently import the base Khordha pilot",
    )
    import_parser.add_argument(
        "--database-url",
        default=os.getenv("DATABASE_URL"),
        help="Target local gramlens_validation_* PostgreSQL URL (defaults to DATABASE_URL).",
    )
    import_parser.add_argument(
        "--derive-intelligence",
        action="store_true",
        help="Generate profiles, accessibility, gaps and recommendations deterministically",
    )
    import_parser.add_argument(
        "--output",
        type=Path,
        help="Optional JSON report path",
    )

    verify_parser = subparsers.add_parser(
        "verify",
        help="Verify an imported pilot database against exact expected counts",
    )
    verify_parser.add_argument(
        "--database-url",
        default=os.getenv("DATABASE_URL"),
        help="Target local gramlens_validation_* PostgreSQL URL (defaults to DATABASE_URL).",
    )
    verify_parser.add_argument(
        "--output",
        type=Path,
        help="Optional JSON report path",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "validate":
            report = {
                "validated_at": datetime.now(UTC).isoformat(),
                "source_validation": validate_sources(),
                "verified": True,
            }
        elif args.command == "import":
            if not args.database_url:
                raise PilotValidationError(
                    "Provide --database-url or set DATABASE_URL to a local "
                    "gramlens_validation_* database."
                )
            report = import_pilot(
                args.database_url,
                derive_intelligence=args.derive_intelligence,
            )
            report["verified"] = True
        else:
            if not args.database_url:
                raise PilotValidationError(
                    "Provide --database-url or set DATABASE_URL to a local "
                    "gramlens_validation_* database."
                )
            report = verify_pilot(args.database_url)

        rendered = json.dumps(report, indent=2, sort_keys=True)
        print(rendered)
        output = getattr(args, "output", None)
        if output is not None:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered + "\n", encoding="utf-8")
        return 0
    except PilotValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
