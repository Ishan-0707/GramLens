"""Versioned Phase 8 recommendation scoring weights, rules & pluggable cost norm schema.

Epistemic honesty principles:
- Official sector norms (IPHS 2022, RTE 2009, JJM 55 LPCD, PMGSY, RBI) come from
  linked Phase 7 GapMethodologyVersion norms.
- Priority weights, intervention selection rules, and impact decay assumptions are
  explicitly tagged as 'gramlens_assessment_rule' or 'model_assumption'.
- Default indicative cost norms are intentionally unpopulated ('insufficient_data')
  unless explicitly provided via a user/department-configured methodology or per-run
  verified unit rates, preventing fabricated CSR/PWD cost assumptions.
"""

from typing import Any

DEFAULT_PRIORITY_WEIGHTS: dict[str, Any] = {
    "severity": 0.35,
    "population": 0.25,
    "accessibility_equity": 0.20,
    "multi_sector": 0.10,
    "feasibility": 0.10,
    "authority_type": "gramlens_assessment_rule",
    "note": (
        "Transparent composite MCDA weights balancing gap severity, affected population, "
        "travel/accessibility equity, cross-sector clustering, and upgrade vs. greenfield "
        "execution feasibility."
    ),
}

DEFAULT_INTERVENTION_RULES: dict[str, Any] = {
    "authority_type": "gramlens_assessment_rule",
    "default_facility_names": {
        "healthcare": "Sub-Centre / Primary Health Unit",
        "education": "Primary / Upper-Primary School",
        "drinking_water": "Piped Water Supply / Overhead Tank Unit",
        "sanitation": "Community Sanitation & Solid-Liquid Waste Unit",
        "electricity": "Distribution Transformer & Feeder Sub-Unit",
        "roads_transport": "All-Weather Feeder Link & Transit Shelter",
        "markets": "Rural Haat / Agri-Collection Shed",
        "banking": "Banking Correspondent / Rural Micro-Branch Point",
        "agriculture": "Agri-Service & Minor Irrigation Support Unit",
        "other_public": "Gram Panchayat Civic & PDS Seva Kendra",
    },
    "expected_travel_time_by_new_construction_min": {
        "healthcare": 12.0,
        "education": 10.0,
        "drinking_water": 6.0,
        "sanitation": 8.0,
        "electricity": 10.0,
        "roads_transport": 10.0,
        "markets": 15.0,
        "banking": 12.0,
        "agriculture": 14.0,
        "other_public": 10.0,
    },
    "upgrade_preference_note": (
        "When an existing facility serves the village within norm distance but exhibits "
        "operational, condition, or capacity deficits, prioritize restoration, rehabilitation, "
        "or expansion before recommending greenfield new construction."
    ),
    "assumption_variance_default_pct": 15.0,
}

# Intentionally empty by default so unconfigured cost estimation strictly returns
# cost_status='insufficient_data' instead of fabricated prices.
DEFAULT_EMPTY_COST_NORMS: dict[str, Any] = {}

DEFAULT_RECOMMENDATION_METHODOLOGIES: list[dict[str, Any]] = [
    {
        "version_code": "v1.0-phase8-baseline",
        "name": "GramLens Phase 8 Baseline Priority & Non-Fabricated Cost Profile",
        "description": (
            "Default evidence-strict intervention prioritization rules (upgrade before greenfield "
            "where viable). Cost estimation defaults to 'insufficient_data' unless verified "
            "district PWD/SOR or user-configured unit cost norms are attached."
        ),
        "priority_weights_json": DEFAULT_PRIORITY_WEIGHTS,
        "intervention_rules_json": DEFAULT_INTERVENTION_RULES,
        "cost_norms_json": DEFAULT_EMPTY_COST_NORMS,
        "is_active": True,
        "is_default": True,
    },
]
