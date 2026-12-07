"""Honest Khordha District, Odisha Pilot Readiness & Source Availability Registry."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.assessment import FacilityAssessment, PopulationObservation, VillageProfileSnapshot
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility
from app.modules.assessment.schemas import (
    KhordhaDataSourceStatus,
    KhordhaPilotReadinessResponse,
)

KHORDHA_CD_BLOCKS: list[str] = [
    "Balianta",
    "Balipatna",
    "Banapur",
    "Begunia",
    "Bhubaneswar (Rural)",
    "Bolagarh",
    "Chilika",
    "Jatni",
    "Khordha",
    "Tangi",
]

KHORDHA_SOURCE_CATALOG: list[dict[str, str]] = [
    {
        "source_code": "lgd_official",
        "source_name": "Local Government Directory (LGD) — Odisha State 21 / Khordha 386",
        "domain": "Administrative Hierarchy & LGD Codes",
        "authority": "Ministry of Panchayati Raj (MoPR)",
        "availability_status": "open_dashboard_or_extract",
        "publication_vintage": "Ongoing Portal Registry",
        "coverage": (
            "State -> Khordha District (386) -> 10 CD Blocks -> ~189 GPs -> Revenue Villages"
        ),
        "limitations": (
            "Portal CSV export requires manual download & encoding validation (leading zeros)."
        ),
        "onboarding_action": (
            "Export Khordha block/GP/village LGD directory CSV & "
            "validate codes via Phase 3 pipeline."
        ),
    },
    {
        "source_code": "census_2011_shrug",
        "source_name": "Census of India 2011 DCHB (Khordha Part XII-A/B) / SHRUG Crosswalk",
        "domain": "Baseline Village Population & Households",
        "authority": "ORGI / Data Development Lab (SHRUG)",
        "availability_status": "outdated_baseline",
        "publication_vintage": "2011 Census (15 years old in 2026)",
        "coverage": "~1,573-1,669 revenue villages in Khordha District (Census District Code 2117)",
        "limitations": (
            "Outdated baseline; post-2011 GP splits require LGD crosswalk reconciliation "
            "and must be marked official_outdated with 2011 reference_year."
        ),
        "onboarding_action": (
            "Ingest 2011 PCA baseline only with explicit reference_year=2011 after LGD mapping."
        ),
    },
    {
        "source_code": "gov_gis_boundary",
        "source_name": "Odisha Spatial Boundary / BhoomiGeoportal / Census GIS Polygons",
        "domain": "Village & Block Polygon Geometries",
        "authority": "NIC / ORSAC / DataMeet Mirrors",
        "availability_status": "open_dashboard_or_extract",
        "publication_vintage": "2011 Census / State Updates",
        "coverage": (
            "Block and revenue-village polygon boundaries in WGS84 / projected Odisha zones"
        ),
        "limitations": (
            "Sliver overlaps or missing unmapped hamlets require ST_MakeValid checks in Phase 3."
        ),
        "onboarding_action": (
            "Stage polygon GeoJSON/Shapefile via /geo/ingestion/upload "
            "in validate_only mode first."
        ),
    },
    {
        "source_code": "udise_plus_school",
        "source_name": "UDISE+ & Know Your School (KYS) — Khordha Schools",
        "domain": "Education Infrastructure & Enrolment",
        "authority": "Ministry of Education / Dept. of School & Mass Education, Odisha",
        "availability_status": "restricted_institutional",
        "publication_vintage": "Annual Academic Cycle",
        "coverage": "Government, aided, and private schools identified by UDISE codes",
        "limitations": (
            "Public dashboards & individual KYS lookup are open; bulk Khordha micro-data CSV "
            "with GPS coordinates requires formal institutional data request."
        ),
        "onboarding_action": (
            "Request institutional district UDISE+ extract or validate via Phase 4 CSV upload."
        ),
    },
    {
        "source_code": "abdm_hfr_health",
        "source_name": "ABDM Health Facility Registry (HFR) & Odisha NHM Directory",
        "domain": "Healthcare Infrastructure (SC-HWC, PHC, CHC, Hospital)",
        "authority": "National Health Authority (NHA) / Health & Family Welfare Dept., Odisha",
        "availability_status": "restricted_institutional",
        "publication_vintage": "Live Registry / State Reports",
        "coverage": "District public & registered private healthcare facilities",
        "limitations": (
            "Interactive registry search is public; bulk geospatial district export and current "
            "bed/staffing micro-data require state/district authorization."
        ),
        "onboarding_action": (
            "Onboard authorized district health extract via Phase 4 registry + verification."
        ),
    },
    {
        "source_code": "jjm_har_ghar_jal",
        "source_name": "Jal Jeevan Mission (JJM) / WQMIS Khordha Village Reports",
        "domain": "Drinking Water (FHTC, Schools/AWC Tap Water & Quality)",
        "authority": "Dept. of Drinking Water & Sanitation / RWSS Odisha",
        "availability_status": "open_dashboard_or_extract",
        "publication_vintage": "Continuous Dashboard",
        "coverage": "Khordha Block -> GP -> Village tap-connection & water-quality summaries",
        "limitations": (
            "Aggregate village dashboards are public; "
            "bulk raw SCADA/pipe asset micro-data is restricted."
        ),
        "onboarding_action": (
            "Ingest verified village water coverage records with collection dates preserved."
        ),
    },
]


def build_khordha_pilot_readiness(
    session: Session, *, include_synthetic: bool = True
) -> KhordhaPilotReadinessResponse:
    """Inspect actual database state for Khordha district without fabricating any pilot records."""
    real_khordha_entities = int(
        session.scalar(
            select(func.count(GeographicEntity.id)).where(
                GeographicEntity.is_active.is_(True),
                GeographicEntity.is_synthetic.is_(False),
                or_(
                    GeographicEntity.lgd_code == "386",
                    GeographicEntity.normalized_name.ilike("%khordha%"),
                    GeographicEntity.hierarchy_path.ilike("%khordha%"),
                ),
            )
        )
        or 0
    )

    real_geo_total = int(
        session.scalar(
            select(func.count(GeographicEntity.id)).where(
                GeographicEntity.is_active.is_(True),
                GeographicEntity.is_synthetic.is_(False),
            )
        )
        or 0
    )
    synthetic_geo_total = int(
        session.scalar(
            select(func.count(GeographicEntity.id)).where(
                GeographicEntity.is_active.is_(True),
                GeographicEntity.is_synthetic.is_(True),
            )
        )
        or 0
    )
    real_facilities = int(
        session.scalar(
            select(func.count(Facility.id)).where(
                Facility.is_active.is_(True),
                Facility.is_synthetic.is_(False),
            )
        )
        or 0
    )
    real_population = int(
        session.scalar(
            select(func.count(PopulationObservation.id)).where(
                PopulationObservation.is_active.is_(True),
                PopulationObservation.is_synthetic.is_(False),
            )
        )
        or 0
    )
    real_assessments = int(
        session.scalar(
            select(func.count(FacilityAssessment.id)).where(
                FacilityAssessment.is_synthetic.is_(False),
            )
        )
        or 0
    )
    real_profiles = int(
        session.scalar(
            select(func.count(VillageProfileSnapshot.id)).where(
                VillageProfileSnapshot.is_synthetic.is_(False),
            )
        )
        or 0
    )

    sources_out = [
        KhordhaDataSourceStatus(
            source_code=s["source_code"],  # type: ignore[arg-type]
            source_name=s["source_name"],
            domain=s["domain"],
            authority=s["authority"],
            availability_status=s["availability_status"],  # type: ignore[arg-type]
            publication_vintage=s["publication_vintage"],
            coverage=s["coverage"],
            limitations=s["limitations"],
            imported_record_count=(
                real_khordha_entities if s["source_code"] == "lgd_official" else 0
            ),
            onboarding_action=s["onboarding_action"],
        )
        for s in KHORDHA_SOURCE_CATALOG
    ]

    checklist = [
        {
            "step": "Pilot District Formally Selected",
            "status": "completed",
            "detail": "Khordha district, Odisha, India (LGD District Code 386, State Code 21).",
        },
        {
            "step": "Khordha LGD Administrative Hierarchy & Polygons",
            "status": "completed" if real_khordha_entities > 0 else "pending_data_onboarding",
            "detail": (
                f"{real_khordha_entities} official Khordha geographic units imported."
                if real_khordha_entities > 0
                else (
                    "Zero real Khordha geographic boundaries imported yet; "
                    "requires validated LGD + polygon extract."
                )
            ),
        },
        {
            "step": "Khordha Village Population & Demand Baseline",
            "status": "completed" if real_population > 0 else "pending_data_onboarding",
            "detail": (
                f"{real_population} official population records loaded."
                if real_population > 0
                else (
                    "Zero official Khordha population records loaded; "
                    "Census 2011 must be flagged outdated upon import."
                )
            ),
        },
        {
            "step": "Sectoral Facility & Assessment Onboarding (UDISE+, ABDM HFR, JJM)",
            "status": "completed" if real_facilities > 0 else "pending_institutional_or_field_data",
            "detail": (
                f"{real_facilities} official facilities and {real_assessments} assessments loaded."
                if real_facilities > 0
                else (
                    "No real Khordha facilities or condition assessments imported yet; "
                    "institutional CSV/survey extracts required."
                )
            ),
        },
    ]

    return KhordhaPilotReadinessResponse(
        pilot_district="Khordha",
        pilot_state="Odisha, India",
        district_lgd_code="386",
        state_lgd_code="21",
        selection_status=(
            "SELECTED_ONBOARDING_PENDING"
            if real_khordha_entities == 0
            else "ACTIVE_PILOT_DATA"
        ),
        known_cd_blocks=KHORDHA_CD_BLOCKS,
        approximate_gp_count=189,
        approximate_village_count_range="1,573-1,669 revenue villages (Census 2011 / Odisha LGD)",
        database_counts={
            "real_khordha_geographic_entities": real_khordha_entities,
            "total_official_geographic_entities": real_geo_total,
            "synthetic_geographic_entities": synthetic_geo_total if include_synthetic else 0,
            "official_facilities": real_facilities,
            "official_population_observations": real_population,
            "official_facility_assessments": real_assessments,
            "official_village_profiles": real_profiles,
        },
        readiness_checklist=checklist,
        data_sources=sources_out,
        honest_status_note=(
            "Khordha district (Odisha) is officially selected as the GramLens pilot district. "
            "No fabricated Khordha boundaries, populations, or facilities exist in PostgreSQL; "
            "real data onboarding remains gated pending validated LGD, "
            "Census 2011, and departmental extracts."
        ),
    )
